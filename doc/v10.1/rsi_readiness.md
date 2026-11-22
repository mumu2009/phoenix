# RSI Readiness Audit — can Phoenix do autonomous self-improvement today?

Status: **doc-only audit.** No build was run, no process or config was touched, no git
action was taken. Every claim below cites a file and line; measured numbers are marked
**[M]**, arithmetic from our own measurements **[D]**, unverified **[?]**. Written
2026-11-22 (Asia/Shanghai) at HEAD `00ee27f` (`main` is 47 commits ahead of `origin/main`;
the working tree carried 69 pre-existing entries — 10 modified runtime-state JSONs and 59
untracked test `.db` files + `config/research/window5_units.json` — and **no product source
was modified** before this file was added).

---

## 0. Answer first

**Verdict: L1 (assisted) — and only barely. Phoenix cannot do a closed self-improvement
loop today, on any objective, because the loop's decision term is dead (arithmetic) and
its adoption step is human (by design).**

The single most damning number: the scorer is
`score = 0.5·pass + 0.3·soak + 0.2·clamp(targetΔ)` (`tools/selfmod_tree.ps1:1126`), the
objective-metric hook is opt-in and defaulted off (`:88`), and in the only recorded run
`targetΔ = 0.0` on every node (`runtime_store/selfmod/tree.json:106`, `:289`). So the
reachable maximum for "compiles + tests pass + soak survives" is **0.80**, the discard
threshold is **0.75** (`tree.json:8`, `tools/selfmod_tree.ps1:86`), and a *comment-only*
change scored exactly **0.80** (`doc/v10.1/selfmod_tree.md:326`). A no-op passes at 90 %
of the score a perfect change could reach through that path.

**Top-3 gaps (ranked by what blocks L2):**

1. **No dynamic range and no statistics in the decision gate.** `targetΔ ≡ 0.0`; no CI,
   no p-value, no pre-registration linkage in the scorer. The pre-registration + bootstrap
   + sign-test machinery exists but lives in a *separate* human-driven analysis pipeline
   (`tools/memetic_ab_analyse.py:252`, `:264`; `doc/v10.1/stability_evidence/memetic_ab_prereg_2026-11-21.md:19-24`)
   and is not an input to `score`.
2. **Adoption is human, and rollback leaves the service down.** `select` prints git
   commands and writes `adopted=false` (`tools/selfmod_tree.ps1:1504`); the one deploy
   script that has a health+sha gate restores the old exe and then logs *"rolled back;
   manual restart required"* (`tools/window5_apply.ps1:24`). Nothing monitors a deployed
   sha afterwards and auto-reverts.
3. **No experiment memory and no experiment scheduler.** `tree.json` records only selfmod
   tree nodes (2 nodes, both doc-only). Closed questions live in prose
   (`doc/v10.1/rsi_ideas.md:184-191`). The long-run supervisor is a hard-coded script whose
   own comment says missions "do not auto-complete (the 8B almost never emits
   `{"done":true}`)" (`tools/supervisor_longrun.ps1:146-149`).

Deeper version: **RSI here is verification-bound, not intelligence-bound.** Proposal is one
LLM call; judging it costs 22 min (node build) + 30-60 min (node gtest build) + 1-3 min
(tests) + 25 min (soak) ≈ **75-110 machine-minutes per candidate**
(`doc/v10.1/selfmod_tree.md:271-274`, `doc/v10.1/rsi_ideas.md:95-101`).

---

## 1. Capability inventory vs a closed self-improvement loop

Legend: **PRESENT** = artifact exists, exercised, and is the right shape to be automated
without redesign. **PARTIAL** = exists but a specific mechanical link is missing or was
never exercised. **MISSING** = no artifact.

| step | status | evidence (file:line) | what is actually true |
|---|---|---|---|
| **(a) propose change** | **PARTIAL** | `main_hub_parts/111_class_gatewayserver.inc:536-537` (goal containing `SELF-MOD` selects the self-mod branch), `:578-585` (real source span + hoisted `focusTarget` for the coder), `:4797` ("repository file list for the SELF-MOD explore step"); `tools/supervisor_longrun.ps1:176` assigns `SELF-MOD: <goal>` missions; `:50-57` starts the coder expert (qwen2.5-coder-1.5b on :8093) | The runtime can *route* a "modify yourself" goal to a coder model with a real source file in context. But there is **no bridge from the coder's reply to `runtime_store/selfmod/staging/<id>/patch.diff`**: the harness consumes a patch path supplied by a human (`tools/selfmod_tree.ps1:73` `-Patch`, `:405-406` size cap, `:1267-1268` `git apply --check`). The only recorded candidates used hand-written probe diffs (`runtime_store/selfmod/dryrun/probe_a.diff`, `probe_b.diff`). `grep` for `selfModify` across `*.cpp/*.hpp/*.inc` = **0 hits** → the `selfModify.enabled` "hard switch" and `allowPaths/denyPaths/requireTests` named in `doc/v10.1/self_modification_protocol.md:14,69-76` are implemented **inside the PowerShell harness** (`selfmod_tree.ps1:117` `$script:MaxPatchBytes = 204800`, `:459` whitelist rejection), not as runtime config. The doc and the code disagree about where the rails live. |
| **(b) edit code safely** | **PARTIAL** | `tools/selfmod_tree.ps1:1253` (`git worktree add -b selfmod/<ts>-<id>-<slug>`), `:1267-1268` (`apply --check` then `apply`), `:1271-1272` (worktree remove + branch -D on failure), `:1281-1296` (commit **inside the worktree only**, never main); `tools/self_mod_checkpoint.ps1:15-21` (refuses to checkpoint mid-build), `:31-32` (`git add -A` + `git add -f tests/gtest/unit`), `:41-44` (tag `selfmod/<ts>` + rollback hint) | Strong *isolation*: white/deny paths, 200 KB cap, no push/rebase/reset, worktree-only commits, evidence per node. What is missing is **write-back**: the harness never merges (`doc/v10.1/selfmod_tree.md:221-224`), so "edit code safely" = "stage a candidate safely". No automatic diff synthesis means step (a)→(b) is a human seam. |
| **(c) build** | **PARTIAL** | **Test-binary build path (measured, real):** cold parallel gtest build **4.5 min** (270.9 s, 181 TUs, 24 jobs) `doc/v10.1/build_ccache_parallel.md:556`; earlier 5.08 min `doc/v10.1/build_test_speedup.md:105`; warm ccache **38.1 s** (181/181 direct hits, 59.2×) `build_test_speedup.md:108`; incremental **2.0 s** `build_ccache_parallel.md:539-541`. **Production/candidate build path (what the loop needs):** sidecar node build **22.0 / 22.26 min** (`runtime_store/selfmod/tree.json:163`, `:346`), cost model 20-25 min (`selfmod_tree.md:271`) | The 4.5 min / 38 s / 2 s numbers are **gtest-build** numbers produced by `tools/build_parallel.ps1`. The binary the self-mod loop ships is built by a *different* path that was **never upgraded**: `build/tmp/compile_next.bat` is still the legacy one-shot driver (1282 B = `compile_next.legacy.bat` 1282 B) and `build_ccache_parallel.md:247-251` records the ccache swap as *deliberately deferred*. Two further caveats: the 2.0 s incremental result is the **no-op** case ("a partial rebuild after a real header edit" is explicitly still unmeasured, `build_ccache_parallel.md:581`), and the gtest cold number was measured under ambient load from other agents (`build_test_speedup.md:41`, `:58-68`). So "incremental 2 s proven" ≠ "an edit costs 2 s". |
| **(d) run tests** | **PRESENT (with a scope caveat)** | Full suite **2598 tests / 321 suites** `build_test_speedup.md:52`; wide-regression subset **268 tests / 37 suites**, targeted **63**, total 331 per node (`tree.json:116-137`; filters at `doc/v10.1/selfmod_tree.md:138-139`); sharding **2.80×** (19.92 s → 7.12 s, 8 shards, `equivalent=true`) `build_test_speedup.md:160`, proof fields `:173-180`; known flake `AutonomyLoopTest.AutonomyLoopTicksWithoutExternalIterate` `build_test_speedup.md:185-201` | Tests run and sharding is **proven equivalent**, not merely believed. But the *full* 2598-test suite has **never completed a sharded run** (`build_test_speedup.md:203-217`: started, 874/2598 RUNs, aborted; a 16-shard attempt aborted because one test takes 82 s), so "2598 green" is not an existing artifact. In practice the loop's oracle is 331 tests, and it is a **shared main-tree runner** for non-product diffs (`tree.json:112-115`); for any real code change you must build a per-node runner (30-60 min, `selfmod_tree.md:272`). |
| **(e) objective metric + statistical gate** | **PARTIAL** | **Exists, elsewhere and human-driven:** decision rule written before data (`doc/v10.1/stability_evidence/memetic_ab_prereg_2026-11-21.md:19-24`), `bootstrap_ci` (`tools/memetic_ab_analyse.py:252`), `sign_test` (`:264`), rubric (`:196`), MDE table (`doc/v10.1/arch_backlog.md:95`), capability protocol with paired McNemar (`tools/eval_mmlu_protocol.py:16-20`) | **Not wired to the loop.** In the harness the metric term is an untested opt-in (`selfmod_tree.ps1:88` `$TargetMetricCommand = ''`, `:1050` early-returns `$null` when empty), the stored baseline is `null` (`tree.json:48`), and both scored nodes have `targetDelta: 0.0` (`:106`, `:289`). There is **no CI, no p-value, and no prereg-reference** in `score` — the gate is `passed/total` + soak survival. So the machinery for a statistical gate exists; the *decision* does not use it. |
| **(f) deploy / restart safely** | **PARTIAL** | Scheduled-task detachment: `tools/start_production.ps1:6-8` (incident rationale), `:18-21` (`schtasks /create /sc onlogon` + `/run`); backup + sha + health gate: `tools/window5_apply.ps1:9-14` (timestamped backup, `shaBefore`, `shaInstalled`), `:16-19` (stop wrapper + gateway, 3 s, restart), `:21` (300 s `/api/health` poll), `:22-23` (running-process sha), `:24` (mismatch → restore backup) | This is the best-built piece: it verifies the **running process's** sha against the **installed** sha, not just that a process exists — which is exactly the lesson from "SUCCESS but stale binary" (`STATE_2026-11-21_2155.md:54`). Two structural gaps: (i) on failure it copies the backup back and exits 1 saying *"manual restart required"* (`:24`) — the **service stays down**; (ii) it is a one-shot human-invoked script (`-NewExe` must already exist, `:2`) with **no caller** in any automation. |
| **(g) revert on regression** | **PARTIAL → effectively MISSING for regressions** | Binary: `window5_apply.ps1:24`. Code: "auto-revert on failure" is satisfied only because the harness never writes main (`doc/v10.1/selfmod_tree.md:222`) | Two different things are conflated in the protocol. *Candidate* failure is free (nothing to revert, node marked failed/prunable). *Post-adoption regression* has no mechanism: after a change is deployed, nothing compares behaviour/sha over time and nothing reverts. The supervisor restarts a dead gateway but never rolls back a bad one (`tools/supervisor_longrun.ps1:71-93`). No canary, no 72 h watch, no `previous-good-tag` automation. |
| **(h) long-run compute scheduling** | **PARTIAL** | Single-instance mutex `supervisor_longrun.ps1:21-25`; quantity-driven phases (not wall-clock) `:111-136`; health probe every 5 items `:141` + `:71-93` (incl. the STALL-vs-restart fix); backpressure "keep at most 6 Running, retire the oldest" `:146-168`; test phase runs MMLU `:202-215`; unattended nightly rebuild+test `build/tmp/nightly_check.ps1:1-8`, `:17-18`, `:27-30`; detached via `schtasks` `start_production.ps1:18-21` | Real, and it survives session death (that was the point). What it is **not**: a scheduler. There is no queue, no admission control, no per-experiment watchdog/timeout, no heartbeat file, no resume-after-crash, no dependency ordering. It is a hard-coded `while(true)` with two phases that assigns fixed goal strings. Single-box: builds are serialized (each node build is 22 min and the box is also serving a live gateway + 3 llama-servers, `STATE_2026-11-21_2155.md:7-12`). |
| **(i) memory of what was tried (experiment ledger)** | **PARTIAL (one narrow instance)** | `runtime_store/selfmod/tree.json` — 429 lines, nodes with `status`, `score`, `evidence[]`, `pruneReason`, `selection{adopted:false}` (`:51-414`, `:416-428`); failure record `runtime_store/selfmod/last_failure.json` | A **real** structured ledger ... for selfmod candidates only, and it contains **2 nodes, both non-product dry runs**, all `cleaned`/`pruned` (`tree.json:76`, `:259`). Every other experiment class keeps its own scattered artifacts (`build/tmp/*`, `doc/v10.1/stability_evidence/*.json`) with no index and no machine-readable "closed question" registry — a need the project has already written down (`doc/v10.1/rsi_ideas.md:184-191`). Also a **path mismatch**: the protocol names `runtime_store/self_mod/` (`self_modification_protocol.md:36,38`) while the harness writes `runtime_store/selfmod/` — `runtime_store/self_mod` does not exist. Any automation written from the protocol text will look in the wrong directory. |

### 1.1 What has actually been executed (the honest denominator)

| fact | value | source |
|---|---|---|
| selfmod candidate nodes ever created | **2** (`n0001`, `n0002`) | `runtime_store/selfmod/tree.json:72`, `:255` |
| of those, touching product source | **0** (both `productDiff: false`, diff = one doc file) | `tree.json:99`, `:282` |
| wall clock of the only run | 22:00:23 → 22:58:34 = **58 min** | `tree.json:4`, `:5` |
| candidate builds that needed retries | both: 3 build attempts each (0 min fail, 20.5 min fail, 22 min ok) | `tree.json:180-197`, `:363-380` |
| adoptions | **0** (`adopted: false`) | `tree.json:426` |
| harness rounds since 2026-11-17 | **0** (tree untouched since) | `tree.json:5` |

That is a **mechanics proof, not a loop**. It is honestly labelled as such
(`selfmod_tree.md:311-316`), but any statement of the form "Phoenix self-modifies" would be
reading one dry run as a capability.

---

## 2. Verdict level, with numbers

### 2.1 The ladder used here

| level | definition | adoption authority |
|---|---|---|
| **L0** | no loop; humans propose, verify, deploy | human |
| **L1** | machine **proposes + runs the verifier**; human reads evidence and decides | human decides |
| **L2** | closed loop on **narrow, mechanically verifiable** objectives (latency, test pass count, delivery rate, crash-free exposure, coverage): machine proposes → verifies → **decides keep/revert** → deploys — within a pre-registered gate | machine decides inside a frozen metric |
| **L3** | closed loop on **general capability** (no narrow objective; the fitness is capability itself) | machine decides |

### 2.2 Where Phoenix is TODAY: **L1**, on three separate axes

- **Proposal + verification: L1, demonstrated once.** One dry-run round staged,
  worktree-patched, built (22 min), targeted-tested (63/63), wide-tested (268/268),
  soaked (12/12 samples, 0 crashes, `stability=1.0`), scored, pruned, selected
  (`tree.json:101-253`, `selfmod_tree.md:318-330`). **n = 1 round, 2 candidates, 0 product diffs.**
- **Decision: below L1 — the decision is arithmetic, not evidence.** Because `targetΔ ≡ 0`,
  the score cannot distinguish a comment from an optimisation; the 0.2 weight is dead. The
  effective gate is binary (compiles+tests+soak) plus a tie-break on **shorter diff**
  (`selfmod_tree.ps1:1372`, `:1390`). A shorter diff is not an improvement.
- **Deployment: below L1 — we never got there.** Rollback is manual-restart
  (`window5_apply.ps1:24`), and nothing watches a deployed sha.
- **L2 is blocked on 3 mechanical items, not on intelligence** (§3).
- **L3 is not close and should not be attempted.** There is no general-capability fitness
  today: the only capability instrument is an MMLU subset; the supervisor runs the
  **legacy n=40 sentinel** (`supervisor_longrun.ps1:204`, `tools/mmlu_subset_eval.py`) and
  *logs* the score to `runtime_store/long_run/mmlu_history.jsonl` (`:207-209`) — it is a
  trend line, not a gate. The statistical version (`tools/eval_mmlu_protocol.py:14-20`,
  paired McNemar, stratified n=400) exists but is not wired into any decision.

### 2.3 Why the L2 target is reachable (the objective menu already has hard-to-game verifiers)

These are measured **with their cost**, which is what makes an L2 loop schedulable:

| narrow objective | instrument | cost / eval | baseline we hold | gameability |
|---|---|---|---|---|
| mission tick **p95 latency** | isolated sidecar soak, 60 s sampling | ~10 min | **p50 29.18 s / p95 64.97 s** over 1,542 ticks (`arch_backlog.md:104`) | medium — needs an output-identity gate |
| **test pass count / fail-to-pass** | gtest 331 (or 268 wide) | 1-3 min + build | 268/268, 63/63 (`tree.json:120-134`) | medium-high; pair with F2P semantics |
| **matrix delivery rate** | vendor server `context_units_used` (counter lives **outside our process**) | ~15 min | 19/19 ticks used=8/skipped=0 (`doc/v10.1/append_before_tip_impl.md`, `a1_unit_delivery.md` §3) | **low** — best candidate |
| **crash-free exposure / λ upper bound** | stability harness C1-C8 | 3 h (S1) | 30.27 h, WER=0, λ<0.1/h (`STATE:26-27`) | low-medium (rule-of-three bound) |
| **row-utility rig accuracy** | frozen 200-item rig, 4 controls | ~50-80 min | 0 % prepend → **60 % tip** (n=25), gate run 80.6 min (`doc/v10.1/unit_row_utility_rig.md`, `rsi_ideas.md:162`) | high (it is a copy task) |

---

## 3. Minimal path to L2 (ranked, each with an acceptance test)

Effort figures are **[D]** engineering estimates for one experienced dev with this codebase;
they exclude build/soak wall clock unless stated. Do them in this order — 2 makes 1 cheap,
3 makes 2 shippable, 4 makes 2 meaningful, 5 makes all of it repeatable.

### (1) Automated experiment ledger + auto pre-registration — **1.5-2 dev-days**
- **Build:** one append-only `runtime_store/experiments/ledger.jsonl` + `<id>/` dir; schema
  `{id, hypothesis, metric, direction, unit, n, MDE, registry_sha, binary_sha, patch_sha,
  item_set_sha, prereg_ts, arms, decision, decision_ts, closed, closed_reason}`.
  `selfmod_tree.ps1 score` writes the record; `selfmod_tree.ps1 expand` **refuses** a goal
  whose metric is not pre-registered, and refuses one on the `closed` list. Migrate
  `tree.json`'s existing 2 nodes as the first rows. Fix the `self_mod`/`selfmod` path
  mismatch in the same commit (§1, item i).
- **Acceptance:** (a) two experiments logged end-to-end with no hand-editing; (b) a
  re-proposal of a closed question is **refused by exit code** (test asserts it); (c)
  `ledger.jsonl` replays the 2 historical nodes byte-identically from `tree.json`.
- **Why first:** it is the *only* item the LLM side cannot fake, and it stops the loop
  re-buying closed questions (LNN, hub prototypes, rows-in-prepend).

### (2) Auto A/B with the existing stats + a keep/revert decision gate — **2-3 dev-days**
- **Build:** replace the constant 0.2 term with a measured target: `score` becomes a
  **lexicographic gate** — hard: `pass==1 ∧ soak_ok ∧ identity_ok`; then maximise
  `targetΔ`. Wire `bootstrap_ci`/`sign_test` (`tools/memetic_ab_analyse.py:252,264`) into
  the scorer so a candidate is only "kept" if the **CI lower bound** clears the
  pre-registered MDE (`arch_backlog.md:95`). Make **no-op score 0** (a zero-diff / no-effect
  candidate must fail the target term by construction).
- **Acceptance:** (a) a no-op scores 0 and fails `minScore`; (b) a known-good vs known-bad
  pair is separated by ≥ the pre-registered MDE, with the CI lower bound > 0 on the good
  side; (c) the gate emits `keep|revert` as a machine-readable field with no human input;
  (d) rerun of the archived dry-run nodes reproduces the same decision.

### (3) Automatic rollback on health / sha / regression failure — **1-2 dev-days**
- **Build:** one `selfmod_apply.ps1` that composes the *already proven* pieces of
  `window5_apply.ps1:9-24`: backup → stop ≤3 s → swap → health+**running-sha** gate (300 s)
  → on failure restore **and restart** and re-probe → on second failure alarm + leave a
  `last_failure.json`. Add a 60-90 min canary watcher (fixed prompt set + rig + p95) that
  auto-reverts on: sha drift, health down, p95 > 1.2× baseline, rig accuracy < baseline −
  MDE. Threading through the scheduled-task supervisor (`start_production.ps1:18-21`).
- **Acceptance:** a **drilled** bad candidate: service restored ≤ **5 min**, zero data
  loss, evidence file written, exit code non-zero, **no human action** — and the pre-drill
  build must be shown to fail the watcher (negative control).

### (4) Pick ONE narrow objective and freeze it — **0.5 dev-day**
- **Recommendation: matrix delivery rate** (server-side `context_units_used`, counter
  outside our process) as primary, with **p95 tick latency** as the second (needs the
  identity gate). Both are already instrumented; both are hard to game.
- **Explicitly reject the mission rubric as the objective:** n=24, `score Δ +0.375`,
  95 % CI **[−0.083, +0.875]**, p=0.5488, MDE **0.83**
  (`doc/v10.1/arch_backlog.md:81`, `:93`, `:95`). The CI spans zero and the MDE is larger
  than any effect we have ever produced; a gate built on it would accept noise ~50 % of the
  time.
- **Acceptance:** the objective is written into a prereg file with an MDE, a kill criterion
  and a "this result closes the question" clause **before** the first candidate runs.

### (5) Compute scheduler with heartbeat-file watchdog — **2-3 dev-days**
- **Build:** a queue (JSONL) + worker loop: claim → detached run → heartbeat file
  (`runtime_store/experiments/<id>/heartbeat`, `ts` every 30 s) → timeout kill by **PID**
  (never by image name — `STATE:55`) → resume/abandon policy → ledger update. Reuse the
  single-instance mutex and quantity-based phase logic from
  `supervisor_longrun.ps1:21-25`, `:137`. Cap concurrency at 1 build + 2 soaks on this box
  (56 logical cores but one 6 GB GPU, `nvidia-smi`: GTX 1660 SUPER).
- **Acceptance:** a 24 h unattended queue of ≥6 experiments completes; ≥1 induced failure
  (kill -9) is detected by heartbeat and recovered without duplicating work; total wall
  clock ≤ 1.3 × the serial sum.

**Total to L2: ~7.5-11.5 dev-days** of engineering, plus experiment wall clock (~75-110
machine-min per candidate today). **No GPU is required for any of it.**

---

## 4. What RSI cannot do yet — honest list

1. **No general-capability fitness.** The only capability instrument is MMLU; the long-run
   loop uses the legacy n=40 sentinel and records it as a trend, not a gate
   (`supervisor_longrun.ps1:204-209`). The statistical version exists
   (`tools/eval_mmlu_protocol.py:14-20`) but nothing decides on it.
2. **The mission rubric A/B is too noisy to be a fitness.** n=24 → MDE 0.83 rubric /
   1,508 chars; observed `score Δ +0.375` with CI `[−0.083, +0.875]`, p=0.5488
   (`arch_backlog.md:81,93,95`). Using it as the objective guarantees the loop "keeps" ~coin
   flips.
3. **No autonomous deployment authorization — and that is deliberate.** `operating_rules.md:11`
   ("Lead does not create branches"), `:42` ("Lead commits"), `self_modification_protocol.md:23`
   (L3 needs a human signature), `selfmod_tree.ps1:1504` (`adopted=false`). The system is
   built to *recommend*. Any "RSI" claim must therefore say "assisted".
4. **No data pipeline that turns work into capability.** `emotion_states.db` has **0 rows**
   and a schema with no history table (2 independent defects,
   `arch_backlog.md:47-55`); the A4 projector is trained on **320 pairs** for 524,288
   parameters and is **not informative** (`informative: false`, centred cosine 0.206,
   residual R² −0.22, common-mean norm share 0.974 —
   `config/io/unit_proj_128_4096.json:9,231,264`); trained heads are **not wired**
   (`doc/v10.1/io_training.md` §7 via `rsi_ideas.md:78`). The loop can improve *code and
   config*, not *the model's knowledge or capability*, because no learning signal reaches
   the model from the loop.
5. **Structural code changes still need human review.** L3 is human-signature by protocol
   (`self_modification_protocol.md:23`); a whitelisted L2 diff can still change a public
   `.hpp` contract (allow list includes `*.hpp`, `selfmod_tree.ps1:459`,
   `selfmod_tree.md:219`), which is an L3 change wearing an L2 badge. No check distinguishes
   them.
6. **Single-box contention is real and it corrupts measurements.** The 37.4 min baseline was
   an "upper bound" because 30-36 cores were taken by other agents' compilers
   (`build_test_speedup.md:41`, `:58-65`); a later block is labelled "lightly contaminated"
   (`build_ccache_parallel.md:568-579`). One GPU, 6 GB, shared with the live gateway and 3
   llama-servers (`STATE:7-12`). Any parallel-candidate plan must budget for this or its
   numbers will be wrong.
7. **No verifier immutability.** The scorer is a PowerShell file the agent can edit. Nothing
   hash-locks `score`, the soak criteria, or the rig items. This is the failure mode the
   project's own incident list is made of (`rsi_ideas.md:107-123`: nine recorded times the
   measurement loop lied to itself). A loop that can edit its own scorer wins on round one.
8. **No statistical power budget.** No rule forbids launching an underpowered run. We have
   already paid for several (`rsi_ideas.md:426` records 1 rep/arm and an MDE of 2,790 chars
   against an observed 1,838, citing `memetic_ab_eval.md` §4).

---

## 5. If the user rents compute: what to run first

**Headline: renting GPU does not unblock RSI.** The gating items in §3 are
engineering days on CPU. GPU buys **n** (distinct data sources → narrower CIs) and **CI
throughput**, and nothing else (`rsi_ideas.md:634-651`). Below, ranked by
(decision changed) / (cost), with GPU/CPU flagged honestly.

### 5.1 Ranked list

| # | run | hardware | cost | success criteria | why now |
|---|---|---|---|---|---|
| **1** | **3-rep A/B on the append-before-tip path** (the current production recipe) | **GPU-assisted** — the 8B already runs `--n-gpu-layers 99` on the local 1660 SUPER (`supervisor_longrun.ps1:41-46`); a rented GPU lets arms run in parallel, it does not change the design | **102 min** for 3 reps × 2 arms × ~17 min (`arch_backlog.md:151`) + ~30 min analysis **[D]** | pre-registered: mechanism gate first (ON arm `context_units_used ≥ 8` on ≥90 % of ticks, median ≥8, budget-error ≤1 %), **then** quality: rubric Δ ≥ +0.83 (n=24 MDE) **and** CI lower > 0, or chars Δ ≥ +1,508 with CI lower > 0; sign test ≥18/24 (`arch_backlog.md:163-166`) | HEAD `00ee27f` just proved **placement** is the lever (rows-only gold−shuffled +60.0 pp, CI [+36.6,+76.6], n=25 — `append_before_tip_impl.md`) and the vendor seam now supports append-before-tip. This is the first time a rows A/B can actually move the model input. Guard: the previous A/B had **70/70 text-path calls and 0 delivered rows** (`arch_backlog.md:25-28`) — assert delivery before reading quality. |
| **2** | **A4 projector on ≥2,000 paired rows** (then 20 k) | **CPU for training** (closed-form ridge, seconds); **GPU for the 4096-d extraction at scale** — CPU is 2.20 s/frame measured (`rsi_ideas.md:162`) | 2,000 pairs ≈ **1.2 h CPU** at 2.2 s/frame; 20 k pairs = "a coffee break" on GPU, a night on CPU (`rsi_ideas.md:604`) | pre-registered A4 gate: `acc(proj) ≥ acc(gold-4096) − 5 pp` **and** `acc(proj) − acc(shuffled) ≥ +10 pp`; plus centred cosine / residual R² **> 0** (today −0.22); report the global-mean baseline beside the raw cosine | current artifact is *delivery plumbing only*: `informative:false`, 320 pairs vs 524,288 params, and raw cosine 0.970 is **beaten by the global mean at 0.9735** (`config/io/unit_proj_128_4096.json:231,264`). Without more pairs this line cannot be decided either way. **Kill criterion:** if R² ≤ 0 at 2 k and 20 k, close the text-row line and keep 4096 media rows only. |
| **3** | **LNN fair re-test at 3-5 k steps with the skip/readout fix** | **CPU only** | **2-4 CPU-hours total** (4 datasets × 3 budgets × 3 candidates × 3 seeds; LTC 7.57 ms/step at 100 k) (`rsi_ideas.md:622-627`) | same pre-registered rule as v2: recommend only if a candidate wins on ≥2 datasets including ≥1 real, budget-matched (params ±10 %, FLOPs ≤1.5×), cross-seed stable (`doc/v10.1/lnn_fair_tables.md` Verdict section) | v2 already ran budgets 1 k/10 k/100 k and every candidate is **`recommended: no`** (LTC/CfC/S4, `lnn_fair_tables.md` Verdict). The *direction* is not a step-count artefact (rollout loses to the mean; few-shot loses to linear), so this is a **cheap closing experiment, not a GPU programme**. The skip-readout variant is the one honest caveat left — stated in `rsi_ideas.md:617-620` from `lnn_fair_evaluation.md` §7.1/§7.2, which I did not read directly. **Do not rent GPU for this.** |
| **4** | **Multi-modal extractor heads — and the extraction that feeds them** | **CPU for head training** — measured in this repo as 6,000 images → 205 s features + seconds of training = **4 m 37 s**, +5.75 pp top-1 / +6.0 pp top-5 on 200-way, 2,000 held-out (quoted from `rsi_ideas.md:166,179`, which cites `io_training.md` §5.1 — I did not re-read that doc); **GPU for corpus scale** (video 4096-d: 1.7-3.4 s/frame CPU) | head training ≈ minutes; the real spend is extraction: 300 clips × 64 frames ≈ **1 GPU-day** (`rsi_ideas.md:566-573`), vs a 60-clip set at 1-2 h CPU | duplicate audit **first** (distinct frames/clip ≥15.5/16, duplicates <2 %, `-vsync 0` mandatory) because a 74.8 %-duplicate extraction already invalidated a published 4/5-PASS verdict (via `rsi_ideas.md:117`); then H2 validity (B/I ≥2.0) **before** any dominance number; then the pre-registered dominance gates | heads are cheap and already positive on image / negative on audio; the bottleneck is **data**, and the trained heads are **not wired** (`rsi_ideas.md:78`, citing `io_training.md` §7) — so a rented GPU here buys a corpus you cannot yet consume. Do the wiring first. |

### 5.2 GPU vs CPU, stated plainly

| item | GPU needed? | what the GPU actually buys |
|---|---|---|
| §3 items 1-5 (ledger, gate, rollback, objective, scheduler) | **No** | nothing — pure engineering |
| 3-rep A/B on append path | **Already on GPU** (local 6 GB) | parallel arms, not a different verdict |
| A4 projector (training) | **No** (ridge, seconds) | — |
| A4 paired data (2 k → 20 k rows) | **CPU feasible** (1.2 h @ 2 k), GPU convenient at 20 k | **n** |
| LNN 3-5 k + skip readout | **No** | nothing (2-4 CPU-h) |
| Extractor heads (training) | **No** (minutes) | — |
| Extractor corpora (video 4096-d, audio 40 ms, LLaVA pairs) | **Yes, this is the only real GPU purchase** | **n** and CI width |
| 0.1 B-sample encoder pretraining | Don't | no verified consumer; months on a 1660-class box (`rsi_ideas.md:660-664`) |

### 5.3 If I could spend the first day of any rental

**Extraction, not training.** One GPU-day: 300 clips × 64 frames with `-vsync 0` + duplicate
audit + the pre-registered H2 gate. It is the only purchase that converts a *currently
undecidable* question (hub dominance / segmentation: all candidates CI ≤ 0 — quoted from
`rsi_ideas.md:182`, which cites `hub_dominance_rework.md` §2.9) into a decided one — and it
simultaneously produces the paired rows that A4 needs and the ≥300 wavs that LNN D3 needs.

**But the honest ordering is: do §3 items 1-2 first (3-5 dev-days, CPU, no rental).** Until
the decision gate has dynamic range, more data only produces more expensive coin flips.

---

## 6. Verification method and limits of this audit

- Read-only: no `compile.bat`, no `compile_next.bat`, no `selfmod_tree.ps1`, no process
  touched, no config edited, no git action. Files read: the 9 named docs plus
  `selfmod_tree.md`, `rsi_ideas.md`, `append_before_tip_impl.md`, `lnn_fair_*`,
  `memetic_ab_prereg`, `unit_proj_128_4096.json`, `tree.json`, `last_failure.json`,
  `score_n0001.json`, and the cited source/script line ranges.
- **Not verified (stated so it is not mistaken for evidence):** whether the append-before-tip
  vendor patch is currently installed on the production server; live gateway/p95 numbers
  (quoted from `arch_backlog.md`, not re-measured); whether the 2 k-/20 k-pair A4 run would
  actually pass (unknown by construction); current MMLU trend.
- The `2598` / `268` / `63` test counts are copied from the docs; I ran no test binary.
- Effort estimates in §3 and costs in §5 are marked **[D]**; they are engineering judgement,
  not measurements.

## 7. One-line verdict (repeated for the record)

**L1 (assisted) — Phoenix proposes and verifies, a human decides and deploys; it is not L2
because its objective-metric term is provably dead (`targetΔ ≡ 0.0`, no-op scores 0.80 vs a
0.75 threshold) and its rollback leaves the service down; the top-3 gaps are (1) a decision
gate with real dynamic range wired to the existing bootstrap/sign-test machinery, (2) an
automated experiment ledger + pre-registration that also blocks closed questions, and
(3) automated deploy/rollback with a post-deploy sha+health+regression watcher.**
