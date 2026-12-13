# Rental package self-test — 2026-12-13

Owner requirement: test the rental package **as shipped** — no modification, rebuild, repack or
patching of the package files (zips, manifests, scripts inside them); extract copies and test
those. No production restart, no `compile.bat`, no git commit, CPU only, wall clock ≤ 3 h.

- Packages tested: `phoenix_rental_supplement_20261130.zip`, `rental_update_20261201.zip`,
  `rental_docs_20261208.zip` (+ the two `.sha256` sidecars that exist).
- Sandbox: `E:\phx_data\rental_test_20261213\root` (extract order supplement → update → docs),
  logs in `E:\phx_data\rental_test_20261213\_reports\`.
- Host: production stack was **live** during the test (`phoenix_main` pid 3384 on :5096,
  pid 14164 on :5081, warm ONNX :5118, llama :8082). Nothing below restarted, stopped or
  bound a production port; the only sandbox-side service attempts used the isolated wrapper
  port base 5296 and were killed afterwards (see §5).

## 0. Verdict in one line

| # | Owner requirement | Verdict | One-line evidence |
|---|---|---|---|
| 1 | Self-update without human intervention | **FAIL** | `install_update.ps1 -Phase Post` → exit 3 (staging needs files that only exist in the base 5.5 GB archive); `verify_update.ps1` → exit 1, 8 PASS / 1 SKIP / 1 FAIL, and the FAIL is only fixable by the forbidden production restart. No packaged entry point runs the 4 manual steps or registers a task. |
| 2 | Self-modification without a compiler | **FAIL** | No mutation generator anywhere. `tools/selfmod_tree.ps1` cannot even start in the rental tree (no `main.cpp`, no `.git`). In an isolated git scaffold it applies+commits a config candidate, then overwrites the candidate config in the worktree (dirty node), and validation needs a compiler / `gtest_runner.exe` that the package does not ship. |
| 3 | Autonomy over several iterations | **FAIL** | `rsi_window.ps1` → exit 1 at line 64 (dot-sources `rsi_common.ps1`, not shipped). Packaged `supervisor.ps1` runs unattended for 43 s / 4 loops but only crash-loops a gateway that dies with `0xC0000135` (DLL not found); zero candidates generated, zero git persistence (no repo exists). |
| 4 | Path to AGI | **NOT REACHABLE** | §6. The package is a static binary + docs drop with a monitoring wrapper. It cannot propose, validate or persist a change, let alone evaluate capability. |

Package payload itself is intact: **all 58 update files and all 8 docs files verify against their
own manifests**, and the supplement verifies 1587/1596 with the 9 differences being exactly the
files the update intentionally supersedes. The failures are in the *flow around* the payload.

---

## 1. Package identity — before and after (must be identical)

All five files were hashed before extraction and re-hashed after every test. **Identical, byte
for byte.**

| file | bytes | sha256 before | sha256 after |
|---|---:|---|---|
| `phoenix_rental_supplement_20261130.zip` | 7,934,296 | `ff381d1d3e69bc7abd49bd17f714a69c46811491561fc53167486be93667ca6b` | same |
| `phoenix_rental_supplement_20261130.zip.sha256` | 105 | `405ca79a9b011b57141b106cd7174ab7f31617ddd0a9663fbd43aaa5679724b2` | same |
| `rental_update_20261201.zip` | 18,439,405 | `1feb19fa7936e0958d004922a7cbb28a0334606e2ab71a028c9f5033705fd066` | same |
| `rental_update_20261201.zip.sha256` | 92 | `372171fc9480e20e77243afb663d7545e99dc7552a5ec63527a1086c279ca5ce` | same |
| `rental_docs_20261208.zip` | 105,245 | `bd2dd02a5119fe9515e020f44c43688dc85e543be188ba8426898edffb2511b4` | same |

- Both `.sha256` sidecars match their zips (`Get-FileHash` == sidecar value).
- **`rental_docs_20261208.zip` ships no `.sha256` sidecar.** The owner's "plus .sha256 files"
  expectation holds for 2 of 3 archives; the docs archive is only self-listed inside its own
  `SHA256SUMS.txt`.
- Raw evidence: `_reports\hashes_before.json`, `_reports\hashes_after.json`.

## 2. Extraction and manifest verification

Extraction (supplement → update → docs) into a clean sandbox: **1,663 files / 120.3 MiB in 4.5 s**
(`phoenix_main.exe` 48,383,317 B). No archive was opened read-write; extraction only wrote into
the sandbox.

| manifest | entries | verified | notes |
|---|---:|---|---|
| `docs\supplement\SHA256SUMS.txt` (supplement) | 1,596 | 1,587 OK, 0 absent, **9 replaced** | the 9 are exactly `supplement ∩ update` (config/research/w5_production_armed.json, 3 doc/v10.1 files, 5 tools/*.py/ps1) — expected supersession by the later archive |
| `docs\update_20261201\SHA256SUMS.txt` (update copy) | 58 | **58/58 OK** | byte-identical to the update zip's own root copy (`35f0376a…`) |
| `SHA256SUMS.txt` at root (after docs) | 8 | **8/8 OK** | this is the **docs** list, not the update list |

**Archive collision (as-is, mandated order) — the root manifest is clobbered.** The docs archive
carries a root `SHA256SUMS.txt` (8 entries, 792 B) and lands last. After extraction the root file
is byte-identical to the docs zip's entry (`sha256 3f116e46d59d3681bab4914315935491c3b660e13311052753b95a346433659b`),
so the update's 58-entry list (`6118 B`) exists only at `docs\update_20261201\SHA256SUMS.txt`.
`install_update.ps1 -Phase Post` and `verify_update.ps1` both read **only the root file**, so the
update's own 58-file verification silently shrinks to 8 doc files. `README_UPDATE.md` §7 says the
copy exists so "a later archive overwriting the root list cannot destroy this update's manifest" —
but **no shipped script ever reads that copy**. This is a real verification regression, not a
cosmetic one: a corrupt delta payload would still pass `pack hashes`.

## 3. Test matrix (detailed)

### 3.1 Self-update — FAIL

| step | command (sandbox root) | exit | observed |
|---|---|---:|---|
| status | `powershell -File install_update.ps1 -Phase Status` | 0 | read-only; `vision_encoder_128d.onnx` and `speech_decoder.onnx` reported **ABSENT**, `speech_encoder.onnx` = 7b08b973, `rsi_window.ps1` present |
| pre | `install_update.ps1 -Phase Pre` | 0 | 7 files backed up to `backup_update_20261201\` with `backup_manifest.json`; root `SHA256SUMS.txt` **not** preserved as `SHA256SUMS.base_20261126.txt` because the docs list has 8 lines (< 100-line guard) |
| post | `install_update.ps1 -Phase Post` | **3** | `hash check: 8 files, 0 mismatch` then `FAIL: vision_encoder\best.onnx source missing: …\models\onnx\vision_encoder_128d.onnx` |
| accept | `verify_update.ps1` | **1** | 8 PASS / 1 SKIP / 1 FAIL (table below) |
| restart | `update_restart.cmd` | **not run** | step 1 calls `stop.bat`, which would restart the live production tree; `stop.bat`/`start.bat` are not even in these three archives |

`verify_update.ps1` result (against the live stack, read-only probes):

```
[PASS] pack hashes            8/8 files match SHA256SUMS.txt        <- should be 58
[PASS] phoenix_main.exe on disk FA34AE18
[PASS] gateway health         5096 /api/health 200
[PASS] dashboard              5081 / 200 (2293 bytes)
[PASS] proxy no-auth 401      unauthenticated /api/chat rejected
[PASS] warm :                5118 ok, loaded=True, provider=CPUExecutionProvider
[SKIP] image search cold <= 5 s   warm service or vision encoder not available
[PASS] audio concept 128      mel-CNN encode ok, 128-d, 2898 ms
[PASS] rows counters          rowsNotRouted / rowsDroppedOnFallback / rowsDiversityShortfall / budgetDropped
[FAIL] running exe            b8cef642… <> FA34AE18 -- the old process is still up
RESULT: 8 PASS, 1 SKIP, 1 FAIL   (exit 1)
```

The `running exe` FAIL is the honest consequence of the no-restart constraint and proves the
update is not live until a production restart. It is *not* counted as a package defect.

**What the self-update actually needs (recorded as required):**
- a Phoenix root containing `phoenix_main.exe`, `models\`, `phoenix-rsi\`, `config\phoenix.json`;
- **the base `phoenix_rental_20261126.7z` (5.5 GB)** (and `-Full` for some assets): vision encoder
  and speech decoder live only there; the delta ships no DLL of any kind (`*.dll` count in the
  extracted tree = **0**), which is why the exe cannot even start (§5);
- `7z` + `robocopy` + Windows PowerShell 5.1;
- Administrator for `stop.bat` / `start.bat` inside `update_restart.cmd`;
- a running stack for checks 3–10, plus python+numpy+onnxruntime for :5118 (else SKIP);
- **a human** to run pre-extract `Pre`, the robocopy, `Post`, the restart and `verify_update` —
  nothing in the package schedules, chains or re-runs them (grep: no caller of
  `install_update.ps1`/`update_restart.cmd`; the only task registrations shipped target the
  *supervisor* — `supervisor_task_ops.ps1 -Action InstallWatchdog`, `tools\start_production.ps1`
  `schtasks /create` — never an updater).

### 3.2 Self-modification — FAIL

Intended loop: *generate mutation → apply → validate → commit/rollback, no compiler.*

**a) Harness presence.** `phoenix-rsi\build\tmp\rsi\` contains **only `fixtures\` (8 files)**.
`rsi_common.ps1`, `rsi_supervisor.ps1`, `rsi_config.json` are **not shipped** (README_UPDATE §6
says they are "already current, not re-shipped" — true only on the build box + base archive).

```
powershell -File phoenix-rsi\tools\rsi_window.ps1 -Status   -> exit 1
  . : The term '…\phoenix-rsi\tools\..\build\tmp\rsi\rsi_common.ps1' is not recognized … (line 64)
pwsh 7 same -> exit 1
```

**b) As-is attempt with the git harness** (`tools/selfmod_tree.ps1`, the only mutation applier):

```
pwsh -File tools/selfmod_tree.ps1 selfcheck   -> exit 1
  Exception: RepoRoot does not look like the Phoenix repo: …\root     (guard: main.cpp, line 106)
pwsh -File tools/selfmod_tree.ps1 init        -> exit 1 (same)
```

Hard prerequisites the rental tree does not have: `main.cpp` (no source is shipped at all),
`.git` (deliberately excluded), `build\compile_sources.txt`, `compile_gtest.bat`,
`gtest_runner.exe` (the 276 MB test binary).

**c) Minimal config-change candidate through the packaged task schema.** To reach the *next*
failure point, a documented scaffold was used (clearly not as-is): a throwaway repo with
`main.cpp` + `.git` + `config/phoenix.json`, and a 324-byte unified diff changing
`main.httpThreads` 8 → 7 (a path that is on the harness's hard-coded allow list).

```
pwsh -File tools/selfmod_tree.ps1 init                         -> exit 0  (baseline d879818)
pwsh -File tools/selfmod_tree.ps1 expand main -Patch cfg.diff -NoBuild
                                                               -> exit 0
   node n0001, branch selfmod/20261213-021151-n0001-phoenix, commit 331d64a805
pwsh -File tools/selfmod_tree.ps1 build n0001                  -> exit 1
   ERROR: missing …\build\compile_sources.txt - build the baseline once
pwsh -File tools/selfmod_tree.ps1 score n0001 -SoakSeconds 5   -> exit 1
   ERROR: no usable gtest runner for n0001 … (shared gtest_runner.exe not shipped)
pwsh -File tools/selfmod_tree.ps1 select                       -> exit 0
   "select: no scored leaf candidates; run expand/score first"
```

Additional defect found while doing this (harness bug, not just a missing asset):

- **The config candidate is committed and then immediately overwritten in the worktree.**
  `expand` applies the patch and commits it (`HEAD:config/phoenix.json` = 7), then calls
  `Copy-SharedInputs` (line 1298) which copies the *main tree's* `config\phoenix.json` over the
  worktree copy. `-NoInheritConfig` is referenced at line 784 but **is not declared as a
  parameter**, so the copy always happens. Result: `git status` in the node = `M config/phoenix.json`,
  working-tree value = 8 while HEAD = 7. Any config candidate is therefore *validated against the
  old config*; the candidate never takes effect at runtime.
- **The node diff stat counts the harness's own patch copy**, not the changed file:
  `diff.files = ["build/tmp/selfmod/patch.n0001.diff"]`, `+13/-0`, instead of
  `config/phoenix.json +1/-1`. `productDiff` classification and the "shorter diff" tie-break feed
  on this.

**d) Commit / rollback semantics (from code + observed).** A candidate is committed **only on its
`selfmod/<ts>-<id>` branch**; `main` is never touched (`git log main` unchanged). Adoption is
`select` printing copy-paste git commands for a human — there is no auto-merge. Failure cleanup
removes the worktree and deletes the branch (lines 1271-1272); for an *adopted* main-tree change
there is **no rollback** (no previous-good tag automation), and untracked files created in the main
tree are never removed by `cleanup` (it only removes worktrees/branches it created).

Verdict: generate = **MISSING**; apply = present but only with source+git that the package omits;
validate = **IMPOSSIBLE without a compiler/test runner**; commit = branch-only; rollback = only for
rejected candidates, never for adopted changes.

### 3.3 Autonomy — FAIL

- `rsi_window.ps1` cannot start (§3.2a), so the intended "2 h/day × 24 sessions" RSI window
  scheduler is dead on arrival: no window, no ledger, no queue.
- Packaged `supervisor.ps1` was run **isolated** (sandbox `-RepoRoot`, distinct mutex
  `Global\PhoenixRentalSelftest20261213`, `-No8B -NoCoder`, `-ProbeEverySec 8`,
  `-DefaultGatewayPort 5296`, `AI_WRAPPER_PORT_BASE=5296`) for 43 s / 4 loops:

```
supervisor.log:  mutex acquired; probe-only mode every 8s; gateway wrapper started pid=66188
                 10:13:27 gateway port DOWN pid=0
                 10:13:38 gateway port DOWN pid=53592 ageSec=0
                 10:13:50 gateway port DOWN pid=8904  ageSec=11
                 10:14:02 gateway port DOWN pid=39420 ageSec=6
gateway_loop.log: picked port 5296 -> gateway started -> exited
                 exitCode=unavailable  afterSec=0
                 exitCode=-1073741515 afterSec=7   (0xC0000135 STATUS_DLL_NOT_FOUND)
                 exitCode=-1073741515 afterSec=7
heartbeat:       {"loop":4,"phase":"probe-idle","uptimeSec":43,"gwPort":5296}
```

So the supervisor loop itself is alive and writes heartbeats, but the stack it supervises **cannot
boot from a delta-only tree** (no DLLs, no base models) and is respawned every ~10 s with no
backoff — a crash loop, not progress.

- **Does any candidate get generated without an external agent? No.** In probe mode there is no
  mission/self-mod call at all; in `train` mode the supervisor only POSTs fixed goal strings
  (`SELF-MOD: …` etc.) to `/api/mission/assign` — no code path writes a patch. `rsi_readiness.md`
  (shipped) states it plainly: *"there is no bridge from the coder's reply to
  `runtime_store/selfmod/staging/<id>/patch.diff`; the harness consumes a patch path supplied by a
  human."*
- **Does anything persist in git? No.** The rental tree contains no `.git`; nothing was committed
  anywhere. The only persistence observed is runtime state under the sandbox
  `runtime_store\long_run\` (heartbeat, logs, `port.txt`, `gateway_wrapper.pid`).
- No packaged installer registers the RSI tasks; on this host `PhoenixRsiSupervisor` (Disabled) /
  `PhoenixRsiWatchdog` (Ready) exist from the build box, and nothing in the three archives creates
  them.

---

## 4. Exact failure points (ordered by severity)

| # | Failure point | Evidence |
|---|---|---|
| F1 | `install_update.ps1 -Phase Post` **exits 3** and cannot complete on a delta-only tree: staging requires `models\onnx\vision_encoder_128d.onnx` / `speech_decoder.onnx`, which are only in the base 5.5 GB archive. No preflight says "base archive required"; it fails mid-way, after mutating `backup_update_20261201\`. | `_reports\03_install_post.log`, exit 3 |
| F2 | **Root `SHA256SUMS.txt` is clobbered by the docs archive**, so both `Post` and `verify_update` verify 8 files instead of the update's 58. The surviving copy (`docs\update_20261201\SHA256SUMS.txt`, 58/58 valid) is read by nothing. | §2; `_reports\04_verify_update.log` line `pack hashes 8/8` |
| F3 | `update_restart.cmd` depends on `stop.bat` / `start.bat`, **not present in these three archives**, and unconditionally stops the live tree (requires Administrator). Nothing checks that a stack is running, and the `:5118` start step collides with an existing warm service. | `update_restart.cmd:18-39`; not executed (would restart production) |
| F4 | **No self-update entry point**: no script chains Pre → extract → Post → restart → verify, no scheduled task, no signature check beyond the pack's own SHA-256, no idempotent re-run, no automatic rollback. | grep "install_update\|update_restart" = only self-references; scheduled-task inventory has no updater |
| F5 | **RSI harness missing its modules**: `rsi_window.ps1` exit 1 at line 64; `rsi_common.ps1`, `rsi_supervisor.ps1`, `rsi_config.json` absent; `phoenix-rsi\build\tmp\rsi\` contains only `fixtures\`. | `_reports\05_rsi_window_status.log`, `05b_…ps7.log` |
| F6 | **No mutation generator**: `selfmod_tree.ps1 expand` requires a pre-written `-Patch`; zero code turns a goal or model output into a diff. | §3.2c; shipped `rsi_readiness.md` says the same |
| F7 | **No compile-free validator**: `build` needs `build\compile_sources.txt` (+ g++, `compile_gtest.bat`); `score` needs a per-node runner or the unshipped `gtest_runner.exe`. Validation is impossible in the rental package. | `_reports\11_…`, `12_…` exit 1 |
| F8 | **Harness corrupts config candidates**: `Copy-SharedInputs` (line 1298, `$NoInheritConfig` undeclared) overwrites the worktree config with main's; node is dirty and untested. Diff stat also counts its own `patch.nNNNN.diff`. | `git status` = `M config/phoenix.json` (HEAD 7, worktree 8) |
| F9 | **No write-back / no adopted-change rollback**: `select` prints human commands; main is never merged; no previous-good tag, no canary, no auto-revert after deployment. | `_reports\13_selfmod_select.log` |
| F10 | **Supervisor crash-loops on a delta-only tree** (`0xC0000135`, 3 respawns / 43 s, no backoff) because the archives ship no DLLs and no base model assets; no preflight detects this before spawning. | `root\runtime_store\long_run\gateway_loop.log` |
| F11 | `rental_docs_20261208.zip` has **no `.sha256` sidecar** (the other two do). | §1 |

## 5. AGI path — blunt

**AGI is not a property this package can reach, and nothing in it is on a path to it.** The package
is a frozen binary (`FA34AE18`) plus config, docs, one warm-ONNX sidecar and a *monitoring*
supervisor. It has no source, no compiler, no test oracle, no mutation generator and no fitness
function. At best it is an appliance that can be restarted and probed.

Concrete missing pieces, with what "present" would have to look like:

| gap | current state | minimum to be real |
|---|---|---|
| **Candidate generation** | none (`-Patch` supplied by a human) | a packaged generator that turns a goal into a diff and writes `staging/<id>/patch.diff`; provenance recorded |
| **Objective / fitness** | binary "compiles + tests + soak" and a constant 0.2 target term; `select` refuses unscored nodes | a measured target metric with a pre-registered acceptance rule and confidence bound (the shipped `rsi_readiness.md` F2 already proposes this) |
| **Compile-free validators** | none — validation needs g++ and an unshipped `gtest_runner.exe` | schema/behaviour validators that run on the shipped binary (config schema, health + latency + output-shape gates, golden traces), with a negative control that must fail |
| **Persistence** | branch-only commits, no repo shipped, no ledger; runtime state is JSON logs | an append-only experiment ledger (`experiments/ledger.jsonl`) + resumable queue, and a real git repo (or content-addressed store) on the box |
| **Safety** | path allow/deny list inside a PS1; no signature verification of updates; no rollback for adopted changes | signed packages, enforced policy outside the agent's write scope, canary + auto-revert to a previous-good tag |
| **Evaluation harness** | `verify_update.ps1` (10 install checks) + a 331-test oracle that is not shipped | capability benchmark with held-out sets, pre-registration, and a frozen baseline binary to compare against |
| **Compute budget** | 2 h/day GPU window is *documented*, but `rsi_window.ps1` cannot run | a working window scheduler with resume, per-candidate cost accounting and admission control |

**Measurable stepping stone** (what a future package should be able to demonstrate, and what this
one cannot): *one command, unattended, on the isolated box* — `selfmod_apply.ps1` reads a goal,
generates **one** config-only candidate, validates it with a compile-free schema + behaviour gate
(the candidate config actually in effect), commits it on a branch, restarts only its own sidecar,
shows the metric delta vs the frozen baseline, and can roll back to the previous hash in ≤ 5 min.
Success = 3 consecutive windows, zero human steps, 1 adopted improvement, 0 production
interruptions, and a drilled bad candidate that is rejected. That is a self-modifying system.
AGI additionally needs the missing pieces above (objective, evaluation, safety, budget) — no
current artifact in this package measures any of them.

## 6. What a future package must add (no modification made now)

**P0 — the package is not installable/testable without these**
1. A single **updater entry point** (`update.cmd`) that does preflight → extract → stage →
   verify → restart → rollback, is idempotent, requires no manual robocopy step, and refuses
   clearly when the base archive is missing ("this delta needs `phoenix_rental_20261126.7z`")
   instead of failing at `Post` with exit 3.
2. **Manifest namespacing**: keep each archive's list at its own path and make every verifier take
   `-Sums <path>`; `Post`/`verify_update` must verify the *update's* 58 entries, not whatever the
   last-extracted archive put at the root. Add the missing `.sha256` for the docs archive.
3. **Ship `stop.bat` / `start.bat`** (or make `update_restart.cmd` drive the supervisor), with an
   explicit "stack is running → this will restart it" confirmation and an elevated-port check.
4. **RSI harness completeness**: ship `rsi_common.ps1`, `rsi_supervisor.ps1`, `rsi_config.json`,
   the window state dirs and the task registration, or delete `rsi_window.ps1` and state that RSI
   is not part of the rental package.

**P1 — required for "self-modifying" to mean anything**
5. A **mutation generator** (goal → patch in `staging/<id>/`, with provenance) and the
   compile-free validator path: config-schema validator + behaviour gate that *uses the candidate
   config* (fix `Copy-SharedInputs`; declare `-NoInheritConfig`; stop counting the harness's own
   patch file in the diff stat).
6. A **shipped oracle**: either a prebuilt `gtest_runner.exe` (or a small per-node test binary) or
   an explicitly scoped "non-product candidates only" validator, plus a drilled negative control.
7. **Write-back and rollback**: a `selfmod_apply.ps1` that adopts a scored candidate to a
   previous-good tag and can revert in ≤ 5 min; no human copy-paste.

**P2 — required for "autonomous" and for any credible AGI claim**
8. An **experiment ledger + queue** (JSONL, resumable, one build + two soaks concurrency cap) and
   a window scheduler that resumes across the 2 h/day power cycle.
9. **Supervisor preflight + backoff**: check DLLs/models before spawning (fail fast with a named
   missing file), exponential respawn backoff, and never rotate ports in a tight loop.
10. **Safety/evaluation**: signed updates, policy outside the agent's write scope, a capability
    benchmark with held-out sets and a frozen baseline, and a per-candidate compute budget.

## 7. Evidence index

| file | content |
|---|---|
| `_reports\hashes_before.json`, `_reports\hashes_after.json` | package sha256 before/after (identical) |
| `_reports\01_install_status.log` | `install_update.ps1 -Phase Status`, exit 0 |
| `_reports\02_install_pre.log` | `-Phase Pre`, exit 0, backups + SHA256SUMS non-preservation |
| `_reports\03_install_post.log` | `-Phase Post`, **exit 3**, 8-file hash check, staging failure |
| `_reports\04_verify_update.log` | `verify_update.ps1`, **exit 1**, 8 PASS / 1 SKIP / 1 FAIL |
| `_reports\05_rsi_window_status.log`, `05b_…ps7.log` | `rsi_window.ps1 -Status`, **exit 1** (PS 5.1 and 7.6.11) |
| `_reports\06_selfmod_selfcheck.log`, `07_selfmod_init.log` | `selfmod_tree.ps1` as-is, **exit 1** (no `main.cpp`) |
| `_reports\09_…init_probe.log`, `10_…expand_config.log` | documented scaffold: init + expand config candidate |
| `_reports\11_selfmod_build_node.log`, `12_…score_node.log`, `13_…select.log` | build/score **exit 1**, select = human adoption |
| `_reports\14_supervisor_probe.*`, `_reports\15_supervisor_task_status.log` | 43 s / 4-loop isolated supervisor run; scheduled-task inventory (no updater) |
| `root\runtime_store\long_run\supervisor.log`, `gateway_loop.log`, `supervisor_heartbeat.json` | crash-loop evidence (`0xC0000135`, 3 respawns) |

## 8. Attestation

- No package file was modified, rebuilt, repacked or patched; all five files are byte-identical
  before/after (§1). The sandbox `backup_update_20261201\` and the probe repo are **copies**, not
  the originals.
- No production restart, no `compile.bat`, no git commit to any project repo, no production
  service started or stopped. The isolated supervisor run used port base 5296 and a distinct
  mutex, and its process tree was terminated; production pids 3384 / 14164 (:5096 / :5081) and the
  llama servers were untouched.
- CPU only; total wall clock ≈ 15 min.
