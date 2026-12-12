# Peer architecture audit — the six-layer "RSI + long-context" platform vs what Phoenix v10.1 actually has

Status: **audit + one offline experiment.** No build, no `compile.bat`, no process or config
touched, no git action, no production restart, no model calls. CPU only. Written 2026-12-12
(Asia/Shanghai) from HEAD's working tree. Every claim cites a file and line; measured numbers are
marked **[M]**, arithmetic from our own measurements **[D]**, unverified **[?]**.

Scope is **two trees**: `E:\079\v6.0Alixander\phoenix` (the product) and
`E:\079\v6.0Alixander\phoenix-rsi` (a `main`-branch checkout of the same repo that carries the RSI
runtime under `build/tmp/rsi/`, found during this audit and read-only inspected). Paths beginning
`phoenix-rsi/` refer to the second tree; all others are relative to `phoenix/`.

Companion document: `doc/v10.1/peer_ideas_improved_20261212.md` (the *variant/benefit* layer, by a
sibling agent). This file is the *audit* layer: is the peer's proposal sound, what does Phoenix
already have, and where exactly would an adoption land. §7 reconciles the two.

---

## 0. Answer first

> **Correction made during this audit, recorded deliberately.** The first draft of this file
> inherited the "missing" list from `doc/v10.1/rsi_readiness.md`, which is dated **2026-11-22**.
> That audit was accurate on its date; the RSI harness was locked the **next day**
> (`verifier_manifest.json` `"locked_at": "2026-11-23T11:48:46Z"`) and lives in the **sibling tree
> `E:\079\v6.0Alixander\phoenix-rsi`**, not in `phoenix/`. It is **running right now**
> (`heartbeat.json`: pid 48416, `status: idle`, `uptime_sec: 320858`, `verifier_locked: true`,
> `verifier_ok: true`, `verifier_checked: 14`, `verifier_mismatches: []`). Every claim below that
> touches L0/L2-admission/L3 has been re-verified against that tree.

**Of the 17 rows below: 7 are ALREADY present and running, 5 are PARTIAL (the mechanism exists, a
specific mechanical link is missing), 3 are genuinely NOVEL (drift monitor, curriculum-as-stated,
carrier entropy), and 2 are outright rejections (1+λ elite mutation, drone queue). One further item
must be rejected as an *action* even though half of it exists: the "attention-bias layer" — the
mechanism is already in the vendor patch but is unreachable from Phoenix.**

**The peer's proposal is therefore almost entirely a re-description of a system that is already
built, already hash-locked, and already deciding KEEP/REVERT — plus one concept (carrier entropy)
whose sign the measurement reverses.**

The verdict table, one row per proposed component (order follows the peer's layers):

| # | peer item | verdict | one-line evidence |
|---|---|---|---|
| L0 | immutable policy kernel | **ALREADY** | `phoenix-rsi/build/tmp/rsi/verifier_manifest.json` hash-locks 14 files ("the supervisor refuses to execute on mismatch"); live heartbeat reports `verifier_locked: true, verifier_ok: true, verifier_checked: 14` |
| L1 | 1+λ elite mutation | **REJECT** | sealed (`doc/v7.0/archive/uncontrolled_evolution.md:14-29`); the one measured selection experiment **failed** (p=0.0889) |
| L1 | mutation / sandbox | **ALREADY** | `tools/selfmod_tree.ps1:117` 200 KB cap, whitelist, `git worktree` per candidate (§1 L1 rows) |
| L1 | CAS checkpoint / lineage | **PARTIAL** | `self_mod_checkpoint.ps1` tags + `ledger.jsonl` (36 rows) + `runs/<task>/<stamp>/` replay bundles + `kept.patch`; no content-addressed store |
| L2 | evaluation / gates | **ALREADY (with a dead term)** | `selfmod_tree.ps1:1126` `0.5·pass + 0.3·soak + 0.2·clamp(Δ)`; `targetDelta ≡ 0.0` (`tree.json:106`); the RSI supervisor's own eval is separate and live |
| L2 | semantic drift monitor | **NOVEL — genuinely absent** | no drift statistic in either tree; nearest is a human-run `bootstrap_ci`/`sign_test` (`tools/memetic_ab_analyse.py:252,264`) |
| L2 | curriculum A/B/C | **NOVEL as stated / ALREADY as machinery** | prereg+CI exist in `queue.json` and `memetic_ab_analyse.py`; there is **no gradient loop to put a data curriculum into** (`rsi_readiness.md` §4.4) |
| L2 | closed-questions registry | **ALREADY** | `phoenix-rsi/.../closed_questions.json` (6 items, schema `phoenix.rsi.closed_questions.v1`) + `refusals.jsonl` with a recorded refusal `"duplicate closed hypothesis (exact: T000-harness-smoke)"` |
| L3 | distributed executor | **ALREADY** | `queue.json` + `rsi_supervisor.ps1` (73 KB) + `spawn_children.ps1`/`Run-RsiChild.ps1`, `max_concurrent_children: 2`, per-step timeouts, heartbeat every 60 s, `max_attempts: 2`, 3 recorded `interrupted`+`reopen` recoveries |
| L3 | drone queue | **REJECT** | one box, three processes (`doc/process_topology_and_restart.md:8-14`); the queue that exists is single-host and that is correct for this deployment |
| L3 | human validator | **ALREADY — and structurally not independent** | `operating_rules.md:11,42` (Lead commits; sub-agents never) — one human is author and validator |
| L4 | working / compressed / CAS memory | **ALREADY / PARTIAL** | `context_window_pack.hpp:3-16`, `hierarchical_memory.hpp:24-32`, `graphContext` (`116_section_tail.inc:212-227`) |
| L4 | carrier-entropy estimator | **NOVEL — and the experiment below refutes its stated direction** | §3: ρ(CE, lost) = **+0.708** [+0.694,+0.721]; ρ(CE, importance) = **−0.046** |
| L4 | pluggable attention-bias layer | **PARTIAL — the mechanism exists in the vendor patch and is unreachable** | `phoenix_vendor_733dd8df.patch:1089-1094` `llama_style_adapter_*`; **0** Phoenix-side callers |
| L5 | adversarial evaluation | **PARTIAL** | `/api/learn/adversarial` (`README.md:452`), `doc/algorithm/adversarial_learner_algorithm.md:5-8`; no sealed generator, no coverage accounting |
| — | release gate + semantic watermark | **ALREADY / PARTIAL** | `tools/memetic_watermark.py`, WSI 7.235 [4.941, 7.896] (`memetics_final_report.md:522`); the gate **cannot fail** (operation point implicit) |
| — | audit / evidence array | **ALREADY** | `tree.json` `evidence[]`, `doc/v10.1/stability_evidence/` |

**The single most important correction.** The peer presents carrier entropy as a *protection*
signal ("high uniqueness × shift = must-carry, so bias toward it"). Measured on our own cached
corpus, that is **backwards**: the top carrier-entropy quartile is dropped by a top-k retrieval
compressor **99.9 %** of the time (Q1: 22.1 %), and those same segments are **2.3× less likely**
to contain a checkable value (0.171 vs 0.398). A carrier-entropy bias at λ=1 **lowers** recall of
checkable values from 0.625 to 0.564; an importance bias at λ=1 **raises** it to 0.831. The
quantity is real and strongly predictive — of the *wrong* set. That is not a tuning problem, it is
a sign error in the concept.

---

## 1. Inventory — closest existing mechanism for every proposed component

Legend: **ALREADY** = exists, exercised, right shape. **PARTIAL** = exists but the specific
mechanical link is missing. **NOVEL** = nothing in the tree does this. **INFEASIBLE** = blocked by
this deployment. **RISKY** = adoptable only by reopening a sealed decision.

### L0 — immutable policy kernel

**This layer exists, in the sibling tree, and it is live.** `E:\079\v6.0Alixander\phoenix-rsi` is a
`main`-branch checkout of the same repo; its `build/tmp/rsi/` holds the RSI runtime.

| peer item | closest existing mechanism | class | why (1–2 sentences) |
|---|---|---|---|
| immutable policy kernel | `phoenix-rsi/build/tmp/rsi/verifier_manifest.json` — schema `phoenix.rsi.verifier.v1`, `"locked_by": "Administrator"`, `"note": "Eval scripts and supervisor are hash-locked. Changing them requires a human review and an explicit relock; the supervisor refuses to execute on mismatch."` Hash-locks **14 files**: `rsi_common.ps1`, `Invoke-RsiStep.ps1`, `spawn_children.ps1`, `Run-RsiChild.ps1`, `rsi_supervisor.ps1` and the `eval/*.ps1` gates | **ALREADY** | This **is** the peer's L0, including the refused-to-run-on-mismatch semantics. The live heartbeat reports `"verifier_locked": true, "verifier_ok": true, "verifier_checked": 14, "verifier_mismatches": []`. |
| immutable policy kernel | `doc/v10.1/capability_bench_prereg.sha256`: `7519fd4c…1d2c  doc/v10.1/capability_bench_prereg.md`; `heartbeat.json` also carries `prereg_sha256` and `queue_sha256` per run | **ALREADY (second instance)** | A second, independent instance of the signed-manifest pattern: the prereg and the queue are hashed per run, so a mid-run edit is detectable. |
| immutable policy kernel | `doc/v10.1/operating_rules.md:11,42` + `rsi_config.json` `"allow_commit": false` | **ALREADY (enforced)** | The human-only-commit rule is now also a machine setting, not just prose: the supervisor is configured never to commit. |

**One real gap remains, and it is narrow:** `verifier_manifest.json` covers the **RSI** supervisor
and gates, but **not** the older `tools/selfmod_tree.ps1` scorer (its `score` at `:1126`, its
`MinScore` at `:86`) nor the soak criteria in that file. `rsi_readiness.md` §4.7 was right about
that file; it was wrong about the layer. The fix is to add those three paths to the manifest's
`files[]` — not to build a kernel.

### L1 — mutation and sandbox

| peer item | closest existing mechanism | class | why |
|---|---|---|---|
| mutation in a sandbox | `tools/selfmod_tree.ps1:117` `$script:MaxPatchBytes = 204800`; `:405-406` size rejection; per-candidate `git worktree add -b selfmod/...` (`rsi_readiness.md` §1 b, citing `:1253`, `:1267-1272`, `:1281-1296`); `doc/v10.1/self_modification_protocol.md:24` L2 = checkpoint → patch → `compile.bat` → gtest → 30 min soak → keep/rollback | **ALREADY** | This is a stronger sandbox than the peer describes: path whitelist + deny list, 200 KB cap, worktree-only commits, main never written, fail-closed. |
| 1+λ elite mutation | `doc/v7.0/archive/uncontrolled_evolution.md:14-29` — sealed because *"不受控的自我进化…把'系统行为由谁决定'从人手里交了出去"*; only `MissionGenome::mutate` + `replicate(rate)` retained (`:20-29`) | **RISKY** | Adopting it reopens a decision the project closed **for an ethical reason, not a technical one** — and reopens it into a harness whose scorer is editable (§L0). |
| 1+λ elite mutation | measured history, same file `:57`: `G=10, λ=8`, fitness = completion time + N(0,80), seed 20261025 → **"FAIL es-plan", one-sided Welch p = 0.0889**; §9.11 heritable learning-rate → **"PASS heritable-es", p = 0.00382034** | **ALREADY DECIDED — empirically** | The only statistically significant gain this project ever got from an evolutionary loop came from a **heritable parameter**, not from selection/elitism. Selection itself was noise. |
| elite retention | `MissionLifecycle::adoptEliteLocked` (reopen record, `uncontrolled_evolution.md:55`) and `effectiveMutationRate` softmax-weighted step (0.5–2.0×, *distribution only, no elimination*) | **ALREADY (bounded)** | Elite retention exists as a **lineage record**, deliberately not as an eliminator. That is the safe half of 1+λ and it is already in. |
| CAS checkpoint / lineage | `tools/self_mod_checkpoint.ps1` → `git add -A` → commit → tag `selfmod/<UTC ts>` (`self_modification_protocol.md:27-28`); `runtime_store/selfmod/tree.json` 429 lines of `status/score/evidence[]/pruneReason/selection{adopted:false}`; binary CAS-by-filename: `phoenix_main.prev_05CB84EF_running.exe`, `phoenix_main.rollback_20261201.exe` | **PARTIAL** | Lineage and checkpointing are real; what is missing is *content addressing* (identity = git sha + a hand-typed filename, not a hash) and therefore dedupe/verification of the 48 MB artifacts. |

### L2 — evaluation and gates

| peer item | closest existing mechanism | class | why |
|---|---|---|---|
| release gate | `tools/selfmod_tree.ps1:1126` `$total = 0.5*$passRatio + 0.3*$soakStability + 0.2*$targetDelta`; `:86` `$MinScore = 0.75`; `$script:Weights` at `:116`; scorer emits evidence per node (`:1159-1162`) | **ALREADY** | A real three-term gate with a fixed threshold, a 25 min soak on a rotated port (`:79`, `:876-879`), 63 targeted + 268 wide tests, and per-node evidence. |
| release gate | `runtime_store/selfmod/tree.json:106` `"targetDelta": 0.0`, `:220` `"score=0.5 (pass=1 soak=0 target=0)"` | **ALREADY but broken** | The 0.2 objective term is **provably dead**: a comment-only change reaches 0.80 against a 0.75 threshold (`rsi_readiness.md` §0). A gate that cannot fail a no-op is not a gate. |
| statistical gate | `tools/memetic_ab_analyse.py:252` `def bootstrap_ci(diffs, n=2000, seed=7)`, `:264` `def sign_test(diffs)`; pre-registration written before data (`doc/v10.1/stability_evidence/memetic_ab_prereg_2026-11-21.md:19-24`) | **PARTIAL** | The machinery exists and is **not wired to any decision** — it is a separate human-run analysis pipeline (`rsi_readiness.md` §1 e). |
| pre-flight compute gate | `tools/compute_gate.py:1-9` — *"a run is worth its compute only if it can (a) change a KEEP/REVERT/UNMEASURED decision, or (b) at least halve the relevant CI half-width, at a bounded cost. Everything else is a NO-GO, however cheap."* Returns expected CI half-width, MDE, power, GO / GO-AT-SMALLER-N / NO-GO | **ALREADY — and the peer has no equivalent** | This is the most under-appreciated asset in the inventory: a formal admission-control gate for experiments. The peer's "curriculum selection" is a weaker version of what this file already does. |
| semantic drift monitor | **nothing.** Nearest artefacts: diachronic word vectors for three eras (2021/2022/2026, `data_acquisition_20261201.md:34-36`) and per-release stability evidence (`doc/v10.1/stability_evidence/*.json`) | **NOVEL** | Zero code computes any statistic that answers "has this release drifted from the frozen reference?" The three-era embeddings are the anchor set, already on disk, unused for this. |
| curriculum A/B/C | A/B machinery exists (above); **no curriculum concept anywhere** — the only hits are in the sibling doc that introduced it. There is no gradient-training loop on the served model at all (`rsi_readiness.md` §4.4: "no learning signal reaches the model from the loop") | **NOVEL as stated / INFEASIBLE as a data curriculum** | A *training-data* curriculum cannot be measured here because nothing trains. A *decision* curriculum (which check to run first) is both feasible and already half-built in `compute_gate.py`. |
| closed_questions registry | `phoenix-rsi/build/tmp/rsi/closed_questions.json` — schema `phoenix.rsi.closed_questions.v1`, 6 items with `id`/`text`/`source` (`CQ-LNN-REPLACE`, `CQ-HUB-PERCLIP`, `CQ-ROWS-PREPEND`, `CQ-PCH-BUILD`, `CQ-BIGGER-K`, `CQ-MORE-REPS`), sourced from `doc/v10.1/rsi_ideas.md` §1.4; enforced by the admission gate with `refusals.jsonl` recording `"duplicate closed hypothesis (exact: T000-harness-smoke)"` | **ALREADY** | The prose list was turned into a machine-readable registry **and a working refusal**, with the refusal recorded. `rsi_readiness.md` §3.1 proposed exactly this as a 1.5–2 dev-day build; it landed as `closed_questions.json` + one admission rule. |
| admission gate | `refusals.jsonl` — 5 real refusals: `"prereg missing"` (T-BAD-NOPREREG), `"duplicate closed hypothesis"`, `"gpu-guard-denied: util=86% free=117MB"` (T900), `"gpu task must declare vram_request_mb > 0"` (T090, twice) | **ALREADY** | Admission control that **refuses before any build/eval runs**, including a GPU guard and a VRAM-declaration rule. Nothing in the peer's L2/L3 describes this and it already exists. |
| pre-registration | `queue.json` per-task `prereg: {metric, threshold, n, alpha, direction, require_ci, baseline, mde, rationale}`; `prereg_sha256` written into every ledger row | **ALREADY** | Auto pre-registration, hashed per run. The peer's "curriculum A/B/C" presumes this and does not have it. |
| soak / crash budget | `selfmod_tree.ps1:79` `$SoakMinutes = 25`, `:876-879` rotated-port soak; stability harness C1–C8, 30.27 h exposure, λ<0.1/h (`rsi_readiness.md` §2.3); rule *"同签名崩溃 >1 次/3h 视为未修复"* (`operating_rules.md:38`) | **ALREADY** | The peer's "curriculum selection A/B/C" presumes a survival curve; Phoenix has a crash-rate budget and a soak, but no stage-wise survival curve. |

### L3 — executor and human validator

| peer item | closest existing mechanism | class | why |
|---|---|---|---|
| distributed executor | `phoenix-rsi/build/tmp/rsi/` — `queue.json` (schema `phoenix.rsi.queue.v1`) + `rsi_supervisor.ps1` (73 KB, *"detached loop; reads queue.json, one task at a time"*) + `spawn_children.ps1`/`Run-RsiChild.ps1` + `rsi_config.json` (`max_concurrent_children: 2`, `heartbeat_sec: 60`, `heartbeat_stale_sec: 180`, per-step `default_step_timeout_sec: 900`, `build_timeout_sec: 1800`, `max_attempts: 2`, `gpu_max_util_pct: 30`, `gpu_min_free_mb: 4096`) + `heartbeat.json` (`uptime_sec: 320858`, `seq: 10602`) + `ledger.jsonl` (36 rows: 16 start / 14 finish / 3 interrupted / 3 reopen) + `runs/<task>/<stamp>/` replay bundles | **ALREADY** | This is the peer's L3 executor, **running since 2026-12-08T14:21Z**. It already has the three things `rsi_readiness.md` §3.5 asked for: a queue, a heartbeat file, and resume-after-crash (the three `interrupted` → `reopen` pairs are a `kill -9` drill — `DRILL-002-watchdog-kill`). |
| distributed executor (legacy product path) | `tools/phoenix_supervisor.py` + `tools/supervisor_longrun.ps1` (single-instance mutex `:21-25`, stall-vs-restart `:71-93`, backpressure `:146-168`); `instance_registry.{hpp,cpp}` + `emergency_stop.{hpp,cpp}` (latching E-stop) | **ALREADY (separate concern)** | The product supervisor keeps the service alive; the RSI supervisor runs experiments. The peer conflates them. |
| drone queue | deployment is **three processes on one board**: `llama-server` :8082, `phoenix_main` :5080, `phoenix_main --frontend-only=1` :5081 (`doc/process_topology_and_restart.md:8-14`); the queue that exists is single-host and `max_concurrent_children` is 2 | **INFEASIBLE / IRRELEVANT** | There is no fleet, no drone, no multi-node executor and no consumer for work-stealing. The peer's word names a product that does not exist here; the *useful* part of it is already built (row above). |
| human validator | `doc/v10.1/self_modification_protocol.md:23` — L3 (architecture) requires **人工审批（人必须在场签字）**; `operating_rules.md:11,42`; `rsi_config.json` `"allow_commit": false`; ledger rows carry `needs_human` | **ALREADY — but not independent** | The role exists and is machine-enforced. Independence still does not: the author of the hypothesis, the operator, the reader of the evidence and the committer are one person. Note the ledger already sets `needs_human: false` for threshold-met tasks — the supervisor, not the human, decides. |

### L4 — long-context memory

| peer item | closest existing mechanism | class | why |
|---|---|---|---|
| working / compressed tiers | `context_window_pack.hpp:3-16` — *"Two streams (do not concatenate onto one causal blob): causal: recent full text (sliding) — continuation chain; rag: pinned extractive summary of the dropped head + optional GNN text. … Summaries stay RAG and do not consume causal positions."* Modes `summary` / `full_and_summary`. Wired at `main_hub_parts/000_section_before_config.inc:85`. | **ALREADY** | A two-tier working/compressed design with an explicit rule that summaries do not occupy causal positions. This is the peer's L4 memory tier, already running. |
| tiered promotion / demotion | `hierarchical_memory.hpp:24-32` — `MemorySlot{key,value,createdMs,lastAccessMs,accessCount}`; *"Tier placement is determined by recency and access frequency rather than by a single flag, allowing gradual promotion/demotion across working, short-term and long-term tiers"*; live instance at `111_class_gatewayserver.inc:5038` | **ALREADY** | Working/short/long tiers with recency×frequency placement — the exact "working/compressed" split, plus a promotion policy the peer does not specify. |
| long-context injection | `graphContext` (`116_section_tail.inc:212-227`, `:273-274`) + `cross_context_memory.hpp:1-13` (500-entry cross-context store, word-set-overlap retrieval, `:9-12` *"injected as unit-query I/O (not prompt text)"*) + `modern_context_system.hpp:24-31` (SLIDING_WINDOW / ATTENTION_SINK / HIERARCHICAL / SEMANTIC_CHUNKING / HYBRID) + `partial_matrix_cache.hpp` + `llama-server` slot KV prefix cache | **ALREADY** | Four independent long-context paths already exist; the peer's "L4" describes one of them. |
| **diversity-aware retrieval** (not in the peer's list) | `retrieval_diversity.hpp:1-25` — MMR: `mmr(i) = λ·relevance(i) − (1−λ)·max_{j∈S} sim(i,j)`; live at `mission_experience.hpp:148-166` with `lambda = cfgOr("mission.recallDiversity", 0.7)`; unit-tested (`test_retrieval_diversity.cpp`) | **ALREADY — and it is the piece the peer is missing** | The project already solved "three near-identical recipes fill every slot" with a principled, tested, config-gated selector. It is applied to **experience recall only**, not to `graphContext` / context packing. This, not carrier entropy, is the correct knob for "don't lose the unique carrier". |
| CAS store | `runtime_store` SQLite ledgers, three LMDB trees (in-process, per `process_topology_and_restart.md:12`), `snapshots/`, `checkpoints/`, `runtime_store/experiment_backups/`, git worktree branches + `selfmod/<ts>` tags | **PARTIAL** | Storage and versioning exist in several forms; there is no single content-addressed namespace, and identity is a path + a hand-named file. |
| carrier-entropy estimator | **nothing** computes per-segment redundancy, uniqueness, leave-one-out direction shift, or a retention diagnostic | **NOVEL** | Genuinely absent. §3 tests whether it should exist. |
| pluggable attention-bias layer | `llama_style_adapter_*` — an intrusive **attention-mask bias with an online gradient update**, already inside the canonical vendor patch that produces the live binary: `llama_server_mods/phoenix_vendor_733dd8df.patch:1089-1094` (API: `enable`, `set_target`, `configure`, `train_step`, `get_bias`), implemented against `include/llama.h` + `src/llama-context.{cpp,h}` (files touched list), and described at `llama_server_mods/README.md:25` | **PARTIAL — mechanism exists, incompatible with the serving seam** | The mechanism is **not missing**; the reachability is. **Zero** callers of `style_adapter` exist in any `.hpp/.cpp/.inc/.py/.ps1` (grep: 0 hits outside the patch files), the 8B runs in a **separate process** (`llama-server` :8082), and no HTTP surface exposes it. Phoenix's own hooks are stubs: `llamacpp_emotion_adjuster.cpp:300-317` prints `"[EmotionHooks] Forward pass begin/end"` and nothing else. |
| attention-bias plumbing, used | `inferenceOptions["logit_bias"] = emotionLogitBias` — `116_section_tail.inc:2512-2514`; `opts["logit_bias"] = bias` — `111_class_gatewayserver.inc:2312` | **ALREADY** | A *token*-level bias is already plumbed end-to-end through the HTTP seam. This is the honest substitute for an attention-level bias. |

### L5 — adversarial evaluation

| peer item | closest existing mechanism | class | why |
|---|---|---|---|
| adversarial harness | `/api/learn/adversarial` + `/api/learn/adversarial/latest` (`README.md:452-453`), `--disable-adv`/`AI_DISABLE_ADV` (`README.md:390`), `doc/algorithm/adversarial_learner_algorithm.md:5-25` (red-team/blue-team loop, adversarial augmentation, bounded perturbation budget) | **PARTIAL** | The loop exists and is addressable; it has **no sealed generator** (the attacker can see the detector's coefficients) and **no coverage accounting**. |
| adversarial gate suite | the **only** real gate suite in the tree is the watermark's: *"All six families pass 15/15 automated gates"* (`memetic_watermark_design.md:46-47`), with an addressee gate, a PII gate, hard gates `R_hi < 1`, and a checklist re-run (`:533`) | **ALREADY (15 gates) / PARTIAL (adversarial)** | There is a template for a 15-gate suite and it is not applied to the adversarial harness. |
| memetic / content safety | `memebarrier_phrase_blocklist.hpp`, `memebarrier_phrase_feedback.hpp`, `memetic_watermark.py` (64 KB) | **ALREADY** | Content-side defence exists; the peer's "adversarial evaluation" adds independence, not machinery. |

### Cross-cutting: release gate + watermark

| peer item | closest existing mechanism | class | why |
|---|---|---|---|
| semantic watermark | `tools/memetic_watermark.py` — subcommands `plan` `:1394`, `apply` `:1396`, `verify` `:1400`, `check` `:1405` (*"re-run harmlessness gates"*, `cmd_check` at `:1312`); the checklist idiom is described at `memetic_watermark_design.md:533` (*"re-run the gates and print the checklist"*). Registry artifact: `doc/v10.1/memetic_data/latest/watermark_registry.json` — `"WSI_bits": 7.235`, `"WSI_ci95"`, `"WSI_conservative_bits": 5.841`; definitions at `memetic_freeze_20261201.md:29-30` and `memetic_watermark_design.md:435-448` | **ALREADY** | A measured, CI'd, registry-backed watermark with a stated false-positive budget α_eff = 5.996e-06 (`memetics_final_report.md:522`). The peer's "semantic watermark" is this, minus the numbers. |
| release gate **with** semantic watermark | the 15 gates + **human signature** (人工签署) — `memetics_final_report.md:49,96`; `gates_all_pass = true` (`:524`) | **PARTIAL** | The gate is real and passes, but the **operation point** (copy depth d\*, detector k, TPR floor, which WSI to quote) is implicit, so the gate cannot fail. The sibling doc measures the consequence: p_det(k=2, d=0.25) = **0.615 vs a 0.75 floor**, n_needed **21 vs 16**, conservative WSI **5.841 vs 7.235**. |
| audit | `tree.json` `evidence[]` per node, `doc/v10.1/stability_evidence/*.json` (per-release proof files), `runtime_store/long_run/ALERTS/*.json` | **ALREADY** | Evidence-per-decision is already the house style; the peer adds nothing here. |

---

## 2. Technical critique — the six weak points, with evidence

### (a) 1+λ ES was sealed deliberately; adopting it reopens a known risk — **and the risk was never repaid**

`doc/v7.0/archive/uncontrolled_evolution.md` closes with three reasons, and the first is ethical,
not technical:

> *"模型的最终目的是服务于人的需求。不受控的自我进化意味着实例群体按自己的适应度函数自主繁殖
> 选择——即使目标无害，这也把'系统行为由谁决定'从人手里交了出去。"* (`:16`)

The peer's L1 "1+λ elite mutation" is precisely the sealed object: *"fitness 字段、最优父本保留、
按完成时间的自动选择、跨代自动循环、接班——这些属于封存的'不受控进化'部分"* (`:29`). Reopening
conditions are explicit (`:32-34`): a real supervisor layer, the user's consent for "自动繁殖选择"
inside a task domain, and an independent develop branch.

Two things make adoption *worse* now than at the seal:

1. **The empirical case is negative.** The only selection experiment produced
   **FAIL es-plan, p = 0.0889** with G=10, λ=8, pre-registered numbers and a fixed seed
   (`:57`). The gain that *did* pass (p = 0.0038) came from a heritable learning rate, i.e. from
   **variation**, not from **selection**. Adopting selection buys a risk whose measured payoff in
   this codebase is zero.
2. **The gate it would select against is unverifiable.** The scorer is a PowerShell file with no
   hash lock (L0 row, `rsi_readiness.md` §4.7). Autonomous selection on an editable, dead-weighted
   fitness is the exact composition the project's incident list warns about.

**Verdict: REJECT.** Keep the bounded half that already exists (`MissionGenome::mutate`,
`replicate(rate)`, `effectiveMutationRate` softmax, lineage-only, `mission.evolution.enabled=false`
by default). If elite selection is ever wanted, it belongs in the *supervisor* layer as a
**human-triggered** tournament over already-built candidates, not inside `MissionLifecycle`.

### (b) A semantic-drift budget needs a calibrated anchor set and a null distribution — the proposal gives neither

The peer specifies a "semantic drift monitor" with a budget but no:

- **anchor set** — what is frozen, at which version, and what its reference variance is;
- **null** — what the monitor's statistic looks like when *nothing* drifted;
- **horizon α** — the error rate over the observation window rather than per test.

All three are buyable in this repo **without new data**:

- anchor set: the frozen **331-test set** (63 targeted + 268 wide, `rsi_readiness.md` §1 d), the
  200-item row-utility rig, a fixed prompt set, and the three-era diachronic word vectors
  **already on disk** (`E:\phx_data\memetics_20261201\bailu-diachronic-w2v\processed\w2v_{2021,2022,2026}_seed42.kv`, 433,828 / 452,992 / 526,691 × 200d) as the embedding-residual corpus;
- null: **block permutation** that preserves the serial structure, not point permutation — point
  permutation destroys exactly the autocorrelation that makes a drift monitor fire, so it yields a
  threshold that is far too low (this is the sibling doc's measured FAR 62.4 % → 5.3 % result);
- budget: a stated α over a 2-year horizon, converted into a per-monitor threshold, not "1 % per
  test" (ten monitors × 5 % over two years ≈ 40 % chance of a spurious alarm).

**Verdict: NOVEL and worth building, but not as written.** Adopt only with (i) a named frozen
anchor, (ii) a serial-structure-preserving null, (iii) an alarm budget in a config key, (iv) a
4-week shadow run before the alarm is allowed to gate anything.

### (c) The "attention-bias layer" cannot be added *from Phoenix* — the mechanism exists in the vendor patch and is unreachable

The precise finding, which is stronger than "impossible":

- The layer **exists**: `llama_style_adapter_*` in `phoenix_vendor_733dd8df.patch:1089-1094`
  is an intrusive attention-mask bias with an online gradient update (`train_step` takes
  keyword density, sentiment, punctuation density, graph edge weight and graph residual, and
  returns the effective bias). It is part of the **canonical** patch that reproduces the live
  vendor tree (`llama_server_mods/SUPERSEDED.md:3-15`).
- It is **unreachable**: grep for `style_adapter` across every `.hpp/.cpp/.inc/.py/.ps1` in the
  tree returns **0 hits**. No Phoenix code calls it, no server endpoint exposes it, and the 8B is
  a **separate process** on :8082 (`process_topology_and_restart.md:8-14`). Phoenix's in-tree hooks
  are logging stubs (`llamacpp_emotion_adjuster.cpp:300-317`).
- Touching that path has a **documented failure precedent**: the sibling `enc_dec_separation`
  patch produced degenerate output at temperature > 0 and `GGML_ASSERT(backend_res != nullptr)`
  crashes under load, which is why the `/phx` split path is sealed until the leak is fixed
  (`AGENTS.md`, v8.3 split-backend notes; `llama_server_mods/SUPERSEDED.md:38-53`).

**Feasible substitute, in increasing order of cost:**

1. **Retrieval / prompt-level bias (recommended, ~2 h).** The memory path is ours: reorder or
   reweight what enters `graphContext` and what `appendRecalledMemory` returns. Measured in §3:
   an importance term at λ=1 raises checkable-value recall **0.625 → 0.831** [+0.21 abs, +33 %]
   with no model change. Landing: `cross_context_memory.hpp` (`CcmEntry.importance` at write time
   + an `importanceBias` parameter on `ccmRecall`), `mission_experience.hpp:148-166` (the MMR
   λ already there — add the value term), and the `graphContext` assembly in
   `116_section_tail.inc:212-227`.
2. **Token-level `logit_bias` (already plumbed, ~1 h).** `116_section_tail.inc:2514` and
   `111_class_gatewayserver.inc:2312` already pass a bias map through to `llama-server`. A
   *value-carrying-token* bias is cheap and reversible, but it is a token prior, not an attention
   mechanism, and its effect is unmeasured.
3. **Expose the style adapter over HTTP (weeks, unknown risk).** Requires adding a `/phx/style`
   surface to `examples/server/server.cpp` in the vendor patch, a rebuild on both platforms
   (Windows + RDK aarch64), and a re-validation of the decode path that has already failed once.
   Not recommended.

**Verdict: the peer's L4 attention-bias layer is PARTIAL-at-best and RISKY to reach.** The
substitute is (1); (2) is a cheap experiment; (3) is a distraction.

### (d) "Carrier entropy = direction shift / uniqueness" is under-defined and non-monotone — a testable definition, and the test

The peer's phrase has three separate defects:

1. **Under-defined.** "Direction shift" is not an estimator; there is no formula, no normalisation,
   no unit, and no statement of whether it is per-token, per-segment or per-document.
2. **Non-monotone in the way that matters.** A "uniqueness × shift" product rewards *outliers*; if
   the protection rule is "keep high carriers", the rule also keeps the one-off asides and drops
   the redundant-but-load-bearing restatement. §3 shows the empirical shape: flat across the lower
   half (0.221 / 0.228), then 0.591, then saturation at 0.999 — two plateaus and a cliff, not a
   monotone risk curve.
3. **Degenerate.** The both-high product assigns exactly **0 to 61.4 %** of segments, so the
   statistic cannot rank most of a document.

**Proposed definition (testable, monotone by construction, with a null).** For segment *i* in
document *D* with L2-normalised IDF-weighted vectors `e_i`:

```
redundancy   ρ_i = (1/(n−1)) · Σ_{j≠i} max(0, e_i·e_j)^γ          (γ = 4; γ=1 is the plain mean)
carrier ent. H_i = −log2(ρ_i + ε)                                 (H_i ≥ 0, monotone ↓ in redundancy)
direction shift  s_i = ‖ m̂ − m̂_{−i} ‖₂ ,  m = (1/n)Σe_j ,  m_{−i} = (n·m − e_i)/(n−1)
                     (bounded [0,2]; exactly 0 for a segment sitting on the centroid)
```

The three properties that make it *auditable* rather than rhetorical:

- **Monotone in redundancy by construction** — increasing any `e_i·e_j` can only lower `H_i`. No
  tuning; the sign is a theorem, so the "redundant text gets protected" failure is impossible by
  definition.
- **Null is computable**: block-permute segments *across documents* to get the redundancy
  distribution of unrelated text, then state the protection threshold as a quantile of that null
  (not an eyeballed constant).
- **Falsifiable**: `H_i` must be *monotone increasing* in observed retention loss across the
  budget sweep, and *positively* associated with a checkable-value proxy. §3 measures both and the
  second one fails.

**Verdict: replace "uniqueness × shift" with `H_i` if a retention diagnostic is wanted; do not use
either as a bias term.** §3 shows both the diagnostic value and the sign error.

### (e) "Drone queue" is irrelevant to this deployment — and the queue it gestures at already exists

The entire deployment is three processes on one board — `llama-server` :8082, gateway :5080,
frontend :5081 (`process_topology_and_restart.md:8-14`) — with a supervisor that observes and
restarts them. Replica fan-out is bounded at `mission.maxReplicas` default 4 and depth is a
mission-scoped counter. There is no drone, no fleet, no multi-node executor, and no second worker
to steal from a queue. A work-stealing "drone queue" would have exactly one producer and one
consumer on a 6 GiB box that already serialises a 22 min build.

And the useful half of the idea is already implemented: `phoenix-rsi/build/tmp/rsi/queue.json` +
`rsi_supervisor.ps1` (`"reads queue.json, one task at a time"`) + `spawn_children.ps1` +
`heartbeat.json` (`heartbeat_sec: 60`, `heartbeat_stale_sec: 180`) + per-step timeouts +
`max_attempts: 2` + `runs/<task>/<stamp>/` replay bundles, with three `interrupted` → `reopen`
recoveries in `ledger.jsonl` from a deliberate `kill -9` drill (`DRILL-002-watchdog-kill`).

**Verdict: REJECT the word, keep the code.** The only thing left to buy is *evidence* — one 24 h
unattended run of ≥6 tasks, which `rsi_readiness.md` §3.5 lists as its acceptance test and which the
ledger does not yet contain (14 finishes, all drills/smokes).

### (f) Human-validator independence: a single owner is not an independent validator

`self_modification_protocol.md:23` requires a human signature for L3 and `operating_rules.md:11,42`
makes the Lead the only committer. But the same person:

- writes the hypothesis and the pre-registration,
- runs the harness and reads the evidence,
- signs the adoption and makes the git commit.

At n=1 human there is **no independence to be had** by adding a "validator" role. The only
independence available is *procedural*, and much of it already exists — in the RSI tree, not in the
selfmod tree:

1. **Frozen pre-registration before the run** — `queue.json` carries `prereg{metric, threshold, n,
   alpha, direction, require_ci, baseline, mde}` and every ledger row stores `prereg_sha256`.
   *Already done for RSI tasks; not done for `selfmod_tree.ps1`.*
2. **Mechanically emitted decision** — the RSI supervisor writes `verdict: KEEP` with
   `needs_human: false` when a threshold is met (`DRILL-002` row). In the older path `adopted=false`
   is still hard-coded at `selfmod_tree.ps1:1504`, so there the human still decides.
3. **Blind second reader** — a different model/agent that never sees the hypothesis scores the same
   artefacts. This is the only "independent validator" that exists at n=1, and it is cheap.

So the honest statement is: **independence is mechanical in the RSI path and absent in the selfmod
path.** The fix is to port (1) and (2) into `selfmod_tree.ps1`, not to add a validator role.

**Verdict: the peer's L3 human validator is ALREADY present and structurally NOT independent.**
Adopt the three procedural substitutes; do not claim independence from a single owner.

---

## 3. Feasibility experiment — a retrieval-level proxy for carrier entropy, on real cached text

### 3.1 What was run

| | |
|---|---|
| panel | LZY weibo-hotsearch corpus, `E:\phx_data\memetics_20261201\lzy-weibo-hotsearch\raw\weibo\*.csv` (GB18030 CSV; the `内容` column is a Python repr of a list of posts) |
| unit | one CSV row = one document (a hot topic's post thread); one post = one segment |
| size | **483 documents / 4 964 segments** after filtering (≥8 segments/doc, ≥6 CJK chars, ≥3 in-vocab tokens, verbatim reposts deduped) |
| vectors | `bailu-diachronic-w2v/processed/w2v_2026_seed42.kv`, 200d, 526 691 types, gensim mmap |
| embedding | IDF-weighted mean of content tokens, L2-normalised (the same construction the transmission experiments use) |
| compressor | top-k **retrieval** at k = round(0.5·n); three queries: **A** document centroid (self-summary), **B** last segment (recency), **C** topic title (the realistic RAG query). A segment is *lost* iff not selected. |
| carrier entropy | `CE = max(z_u,0)·max(z_s,0)`, z within document, where `u_i = 1 − max_{j≠i} e_i·e_j` (uniqueness) and `s_i` = leave-one-out direction shift |
| importance | `imp_value` = has a checkable value (ASCII number with a unit / percent / date / money marker); `imp_rare` = mean `−log₂ df` of its content tokens (specificity/entity proxy); `imp = z(imp_value) + z(imp_rare)` |
| null | 4 000 within-document permutations of the `lost` labels (structure preserved) |
| CI | 400 document-clustered bootstrap resamples |
| model calls | **zero**. ~111 s wall clock, CPU only |

Artefacts: `build/tmp/peer_audit_20261212/` — `carrier_entropy_proxy.py`
(sha256 `0604085455F826E0D97E7F992249348468203FF52401E38D0F6E337472CCD8CD`), `report.md`
(`052A3A5593E3EEB138F4EA2FC4C68E1E14162F361756DCE574F15F392DF6E54C`), `results.json`
(`7191C8FC213408290FF2D89E5FD388D0F0601FCED32B4E03155585FD8F266A69`), `panel.csv`
(`083A7407590FD611EE29F1D9B1B463C35AA81D87024E66CE294E5F9ED90275E3`).

### 3.2 Results

**Correlations** (n = 4 964 segments; permutation p = 0.0000 for all CE rows; null sd ≈ 0.015):

| compressor | ρ(CE, lost) | 95 % CI **[M]** | ρ(unique, lost) | ρ(shift, lost) | ρ(imp, lost) | ρ(CE, imp) | ρ(CE, score) | partial ρ(CE,lost \| score) |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| A centroid | **+0.708** | [+0.694, +0.721] | +0.517 | +0.338 | −0.053 [−0.084,−0.023] | **−0.046** [−0.073,−0.014] | −0.709 | +0.469 |
| B recency | +0.438 | [+0.407, +0.466] | +0.319 | +0.228 | −0.056 [−0.086,−0.025] | −0.046 | −0.332 | +0.296 |
| C title | +0.502 | [+0.475, +0.526] | +0.401 | +0.239 | +0.008 [−0.021,+0.042] | −0.046 | −0.454 | +0.319 |

**P(lost) by carrier-entropy quartile** (equal-count rank buckets; CE has an atom at 0):

| compressor | Q1 | Q2 | Q3 | Q4 | trend ρ |
|---|---:|---:|---:|---:|---:|
| A centroid | 0.221 | 0.228 | 0.591 | **0.999** | +1.000 |
| B recency | 0.345 | 0.336 | 0.529 | 0.829 | +0.800 |
| C title | 0.319 | 0.318 | 0.525 | 0.876 | +0.800 |

**Mean checkable-value rate by the same quartiles** (independent of the compressor):

| Q1 | Q2 | Q3 | Q4 |
|---:|---:|---:|---:|
| 0.398 | 0.367 | 0.328 | **0.171** |

Bootstrap for Q4−Q1: **−0.221** [−0.270, −0.175]. `frac(CE = 0) = 0.614` **[M]**.

**Bias counterfactual at fixed k** — recall of checkable-value segments, compressor A:

| λ | importance bias | CE bias |
|---:|---:|---:|
| 0.00 | 0.625 | 0.625 |
| 0.25 | 0.703 | 0.624 |
| 0.50 | 0.759 | 0.629 |
| **1.00** | **0.831** | **0.564** |
| 2.00 | 0.861 | 0.519 |
| 4.00 | 0.859 | 0.485 |

Same shape under B (importance 0.832 vs CE 0.485 at λ=1) and C (0.849 vs 0.562).

### 3.3 What this establishes

1. **The quantity is real and strongly predictive of loss.** ρ(CE, lost) = +0.708 [+0.694,+0.721],
   p < 10⁻⁴ against a within-document permutation null, and the top quartile is lost **99.9 %** of
   the time. Carrier entropy is not noise.
2. **Its sign is the opposite of the peer's story.** The peer says high carriers must be protected;
   the measurement says high-carrier segments are the ones a centroid-seeking compressor
   **discards**. CE marks *the dropped set*, not *the protected set*. If the peer's bias is applied
   as specified, it protects exactly what the compressor was already going to drop — which sounds
   like success until you check importance.
3. **It is not a proxy for importance.** ρ(CE, imp) = −0.046 [−0.073,−0.014] (essentially zero,
   slightly negative), and the checkable-value rate falls **monotonically** across CE quartiles to
   0.171 in Q4. So the segments CE flags are *less* likely to carry the values this project treats
   as the primary retention outcome (the transmission protocol's "exactly four checkable values").
4. **The definition is degenerate.** 61.4 % of segments receive CE = 0, and the loss curve has two
   plateaus then a cliff (0.221 / 0.228 / 0.591 / 0.999) — the non-monotonicity the critique
   predicted, in the specific form "no resolution over the bottom 60 %".
5. **A CE bias hurts; an importance bias helps.** At λ=1: CE −0.061 (−10 % relative), importance
   +0.206 (+33 % relative), saturating by λ=2. The right knob is a **value prior on retrieval**,
   not an entropy prior.
6. **CE is half-redundant with the compressor's own score** (ρ = −0.709, so ~50 % shared variance)
   but retains a residual channel (partial ρ = +0.469). Honest reading: a CE monitor mostly
   re-reports the retrieval score, and its *only* defensible use is as a **post-hoc audit flag**
   ("which segments did the packer drop?") — never as a control input.

### 3.4 Verdict on the peer's L4 carrier-entropy component

**Confirmed as a measurable diagnostic; refuted as stated and rejected as a bias.** The peer's
"high uniqueness × shift → protect" is a sign error on this panel, and the corrected statistic `H_i`
(§2 d) is monotone by construction and can be validated against the same loss labels. If adopted,
it must be an **audit flag on the dropped set**, with the 61 % atom handled by a tie-break and a
minimum-segment rule.

**Honest limits.** One corpus, one language, one domain (Chinese social hot-search), word-level
vectors, a centroid/recency/title retrieval proxy rather than the production packer, and
cross-sectional loss only — **no temporal drift** is measured. The checkable-value gradient could
partly reflect that low-CE segments are templated reposts that quote the hot numbers; §6 records
this as the main rival explanation, and it does not rescue the bias (a templated repost is cheap to
protect and still not worth a bias slot).

---

## 4. Benefit and cost of formalising each item

Cost units: **C** = engineer-hours to land (this codebase, one experienced dev); **CPU/GPU** =
additional machine time; **lines** = approximate diff size. Benefit is stated as *what breaks
without it*.

### 4.1 ALREADY / PARTIAL items — marginal benefit of formalising

| item | what breaks without it | benefit of formalising | C | CPU/GPU | lines |
|---|---|---|---:|---|---:|
| **L0 hash lock** (ALREADY — one gap) | Nothing for the RSI supervisor. The gap is that `verifier_manifest.json`'s 14 files do **not** include `tools/selfmod_tree.ps1` (`score` `:1126`, `MinScore` `:86`, soak criteria), so that subsystem's scorer is still editable | Extend the existing manifest by 3 `files[]` entries + a verify call at the `selfmod_tree.ps1` entry point; closes the last editable-scorer hole for ~2 h instead of building a kernel for ~6 h | 2 | 0 / 0 | ~30 json + 10 ps1 |
| **L1 sandbox** (ALREADY) | Nothing — it works. The residual hole is sharp: the whitelist names `*.hpp` (`self_modification_protocol.md:30`) and `selfmod_tree.ps1:456` short-circuits the extension filter with `if ($ext -eq '.hpp') { return $null }`, so a **public-contract header change is accepted as an L2 patch** | Close the L2/L3 classification hole; prevents silent contract drift | 1–2 | 0 / 0 | ~40 |
| **L1 CAS / lineage** (PARTIAL) | Lineage is real but identity is a git sha + a hand-typed filename; the 48 MB binaries are deduped by eye (`phoenix_main.prev_05CB84EF_running.exe`) | Dedupe + verifiable artifact identity | 8–16 | 0 / 0 | ~250 |
| **L2 gate wiring** (ALREADY, dead term) | The 0.2 objective weight is dead (`targetDelta ≡ 0.0`): a no-op scores 0.80 against a 0.75 threshold. The gate cannot distinguish a comment from an optimisation | Real dynamic range; no-op scores 0; a +MDE effect is kept, noise is not. This is the single highest-value repair in the inventory | 16–24 | 0 / 0 | ~300 |
| **L2 statistical gate** (PARTIAL) | `bootstrap_ci`/`sign_test` exist but no decision consumes them; every "improvement" is a point estimate | Decisions carry CIs and a pre-registered MDE | 8–16 (folded into the row above) | 0 / 0 | ~120 |
| **L2 closed-questions registry** (ALREADY) | Nothing — `closed_questions.json` + the admission refusal are live and a refusal is recorded | (no action) — the marginal gain now is only to *grow* the list as new questions close | 0 | 0 / 0 | 0 |
| **L3 executor / queue** (ALREADY) | Nothing — queue, heartbeat, per-step timeouts, 2-attempt retry, child spawner and replay bundles are live | (no action) | — | — | — |
| **L3 human validator** (ALREADY, not independent) | The appearance of independent review without the substance; a single owner can ratify their own hypothesis | Procedural independence: frozen prereg hash + mechanically emitted `keep`/`revert` + blind second reader | 2–4 | 0 / 0 | ~60 + rule text |
| **L4 memory tiers** (ALREADY) | Nothing — `context_window_pack` + `hierarchical_memory` already do it | (no action) | — | — | — |
| **L4 retrieval diversity** (ALREADY, unused where it matters) | MMR is wired only to experience recall (`mission_experience.hpp:148-166`), not to `graphContext` / context packing — so the production packer is still free to select three near-identical segments | Applying an existing, tested, config-gated selector to the path that actually loses segments; `mission.recallDiversity` is the precedent config key | 3–4 | 0 / 0 | ~80 |
| **L5 adversarial harness** (PARTIAL) | "Passed" is reported on an unmeasured slice of the design space — the sibling measures **3 achieved cells on 1 of 3 models = 0.23 %** of a 432-cell design | A coverage table as a gate field; "passed" becomes "passed on X % of the design space" | 6–8 | 1.4 GPU-h (6.9 k calls) | ~150 |
| **L5 gate suite** (ALREADY: 15 watermark gates) | No template is applied to the adversarial harness | Reuse the existing checklist idiom | 4–6 | 0 / 0 | ~120 |
| **watermark release gate** (PARTIAL) | The gate cannot fail: p_det(k=2, d=0.25) = 0.615 vs a 0.75 floor; n_needed 21 vs 16; conservative WSI 5.841 vs 7.235 | A gate with a stated operation point and a non-zero exit code | 0.5 (doc + registry) | 0 / 0 | ~60 in `memetic_watermark.py` |
| **audit evidence** (ALREADY) | Nothing | (no action) | — | — | — |

### 4.2 NOVEL items — converted to Phoenix-specific variants, with expected benefit per cost

**N1 — Semantic drift monitor, *anchored + null-calibrated + budgeted*.**

- *Peer version*: "semantic drift monitor" with a budget, no anchor, no null.
- *Variant*: two-sided CUSUM on the residual of a weekly frozen-item score, `k = 0.5`,
  `<score> − MA25` anchored to the frozen reference level (series median), threshold from a
  **block-permutation** null that preserves autocorrelation, α expressed over the observation
  horizon and stored in config (`drift.alphaHorizon`, `drift.blockLen`).
- *Anchors that already exist*: 331-test set; 200-item rig; fixed prompt set; the three-era bailu
  w2v corpus for an embedding-residual variant.
- *Benefit*: at the same detection job, false-alarm rate **62.4 % → 5.3 %** and a 2σ step detected
  in ~11 weeks (p90 15) — the sibling's measured numbers; without it, every L2 "keep" on a
  capability objective is confounded by drift within weeks.
- *Cost*: ~2 h stdlib code, 0 GPU, +4 weeks shadow before it may gate anything. **~1.5 D/C.**

**N2 — Curriculum, re-interpreted as an *evidence* curriculum over the existing gate ladder.**

- *Peer version*: data curriculum A/B/C. **Infeasible here** — no gradient loop reaches the served
  model (`rsi_readiness.md` §4.4).
- *Variant*: order the checks by expected decision value using the existing `compute_gate.py`
  `RETRO` history (`:463-509`): cheap-fail-first ladder (targeted gtest → wide → soak → metric),
  with a **stage survival curve** (fraction of candidates surviving each stage) as the calibration.
- *Benefit*: **7.36 h of 19.88 h (37 %) of the 8-run budget saved**; time to first decision
  **3.35 h → 0.33 h (−90 %)** [sibling, computed by importing `compute_gate.py`].
- *Cost*: ~40 lines in `tools/compute_gate.py` + a `--curriculum` flag. **D/C 8.0 — second only to
  the watermark.**

**N3 — Carrier entropy as a *monotone retention diagnostic* `H_i` (never a bias).**

- *Peer version*: uniqueness × direction shift, used as a bias.
- *Variant*: `H_i = −log2(ρ_i + ε)` with `ρ_i` the γ=4 mean similarity (monotone in redundancy by
  construction, §2 d), null = segment permutation across documents, used to **audit the dropped
  set** and to size a re-check budget. Plus the measured rule: **never** add it to the retrieval
  score (λ=1 costs −10 % recall).
- *Benefit*: concentrates observed loss into the top quartile (0.999 vs 0.221) → a re-check budget
  can cover a ~4× smaller audit surface at the same threshold; the rule-out alone prevents a −10 %
  regression.
- *Cost*: ~2 h, 0 GPU. **D/C 1.0 — HOLD** until the temporal correlation is measured (4 weeks of
  shadow).

**N4 — Attention bias → retrieval-value bias (the honest substitute).**

- *Peer version*: attention-logit bias on the 8B.
- *Variant*: `λ·importance` added to the retrieval score at fixed k, `importance = imp_value +
  imp_rare`, default-off (`memory.importanceBias = 0.0`).
- *Benefit*: **+0.206 absolute recall of checkable-value segments at λ=1 (+33 % relative)**,
  saturating by λ=2; strictly better than the CE bias (−0.061). No model change, fully reversible.
- *Cost*: ~2 h code (`CcmEntry.importance`, `ccmRecall` param, MMR value term, `graphContext`
  ordering) + 0.5 h A/B on the cached segments. **D/C 1.75 — adopt.**

**N5 — L0 kernel: *already exists; extend it by three files*.**

- *Peer version*: "immutable policy kernel" (undefined).
- *Already built*: `phoenix-rsi/build/tmp/rsi/verifier_manifest.json` locks 14 files with sha256 and
  the supervisor refuses to execute on mismatch; a live heartbeat reports `verifier_checked: 14`,
  `verifier_mismatches: []`.
- *Variant*: add `tools/selfmod_tree.ps1` to `files[]` (and, if separable, its `score`/`soak`
  region), plus one verify call at that script's entry point so a re-locked or hand-edited scorer
  cannot run. Optionally add the built binary's sha per run — the ledger already records
  `sha`/`sha_after`.
- *Benefit*: closes the last editable scorer. `rsi_readiness.md` §4.7 ("a loop that can edit its own
  scorer wins on round one") stops being true for the selfmod tree.
- *Cost*: ~2 h, 0 GPU, ~30 lines of JSON + 10 lines of PowerShell. **D/C 2.5 — best ratio of the
  three "trust" items.**

**N6 — Queue: *already shipped*.**

- *Peer version*: "drone queue". *Already built*: `queue.json` + `rsi_supervisor.ps1` +
  `spawn_children.ps1` + `heartbeat.json` + per-step timeouts + `max_attempts: 2` +
  `runs/<task>/<stamp>/` replay bundles, with three recorded `interrupted` → `reopen` recoveries.
- *Remaining gap (not a build)*: the supervisor runs **one task at a time** and only
  `max_concurrent_children: 2` children; the acceptance test `rsi_readiness.md` §3.5 asked for
  (≥6 experiments / 24 h, ≥1 induced `kill -9` recovered, wall ≤1.3× serial) is **half-demonstrated**
  — the `kill -9` recovery is done (`DRILL-002`), the unattended ≥6-experiment run is not.
- *Cost*: 0 h of code; one 24 h measurement. **The only thing to buy here is evidence.**

**N7 — Sealed adversarial generator + coverage accounting.** Attacker never sees the detector's
coefficients; the gate reports achieved coverage against a declared design space. *Benefit*: turns
a 0.23 % slice into a measured claim; 1.4 GPU-h. *Cost* 6–8 h. **D/C 0.31.**

---

## 5. Ranking by expected benefit / cost, and the recommended adoption set

Value **D** = 0–5 ordinal (5 = prevents a false claim about the system's own safety/validity;
4 = recurring compute or decision saving; 3 = alert/diagnostic quality; 2 = evidence hygiene).
**C** in hours. D/C is a ranking device, not a utility. Rows are sorted **strictly by D/C**; the
*sequencing* in §5.1 deliberately differs (see the note after the table).

| rank | item | class | D | C (h) | D/C | measured / expected benefit | where it lands |
|---:|---|---|---:|---:|---:|---|---|
| 1 | **watermark operation point** | PARTIAL→ADOPT | 5 | 0.5 | **10.00** | exposes 0.615 vs 0.75 floor; 5.841 vs 7.235 WSI | `tools/memetic_watermark.py` + `watermark_registry.json` |
| 2 | **evidence curriculum in the gate** (N2) | NOVEL→ADOPT | 4 | 0.5 | **8.00** | 37 % of budget saved; first decision 3.35 h → 0.33 h | `tools/compute_gate.py` (`RETRO` `:463`, `retro_rows()` `:512`, `print_retro()` `:521`, `--curriculum`) |
| 3 | **extend the existing manifest to `selfmod_tree.ps1`** | ALREADY→close-the-gap | 5 | 2 | **2.50** | the last editable scorer becomes un-editable; the kernel already exists, it just does not cover this file | `phoenix-rsi/build/tmp/rsi/verifier_manifest.json` `files[]` + a verify call in `tools/selfmod_tree.ps1` |
| 4 | **retrieval value bias** (N4) | NOVEL→ADOPT | 3.5 | 2 | **1.75** | +0.206 recall (+33 %); CE-bias ruled out (−0.061) | `cross_context_memory.hpp`, `mission_experience.hpp:148-166`, `116_section_tail.inc:212-227` |
| 5 | **anchored drift monitor** (N1) | NOVEL→PILOT | 3 | 2 + 4 wk | **1.50** | FAR 62.4 % → 5.3 %; 2σ in 11 wk | new `tools/drift_monitor.py`; anchors = gtest + rig + prompt set |
| 6 | **H_i retention diagnostic** (N3) | NOVEL→HOLD | 2 | 2 | **1.00** | Q4 loss 0.999 vs Q1 0.221; audit-surface ÷4 | `tools/` offline; feeds the re-check budget |
| 7 | **retrieval diversity on the real path** | ALREADY→ADAPT | 3 | 4 | **0.75** | stops 3 near-identical segments filling the budget; tested code already exists | `retrieval_diversity.hpp` → `context_window_pack` / `graphContext` |
| 8 | **adversarial coverage + sealed generator** (N7) | PARTIAL→PILOT | 2.5 | 8 | **0.31** | measured cell coverage instead of a claimed pass; 1.4 GPU-h | `addons`/`api/learn/adversarial` path per `adversarial_learner_algorithm.md` |
| 9 | **gate wiring / dead-term repair** | ALREADY-broken→ADOPT | 5 | 20 | **0.25** | no-op 0.80→0; real +MDE kept, noise not | `tools/selfmod_tree.ps1:1126`, `:86`; `memetic_ab_analyse.py:252,264` |
| 10 | **CAS store** | PARTIAL→DEFER | 1.5 | 12 | **0.125** | dedupe/identity at n=36 ledger rows | `runtime_store/` |
| 11 | **1+λ elite mutation** | RISKY→**REJECT** | — | — | — | measured payoff 0 (p=0.0889); reopens an ethical seal | — |
| 12 | **attention-bias layer on the 8B** | RISKY→**REJECT** | — | — | — | mechanism exists in the vendor patch but is unreachable; sibling patch already failed | — |
| 13 | **drone queue** | INFEASIBLE→**REJECT** | — | — | — | one board, three processes; the useful half (queue/heartbeat/resume) already ships | — |

**Ratio ≠ order of work.** D/C favours cheap changes, so ranks 1–2 (one hour, no GPU) ship first.
Rank 3 (2 h) should be built **with** rank 9 (20 h), because the manifest is what certifies that the
repaired gate has not been edited afterwards; the 2-hour manifest looks cheap only because the
20-hour repair it protects is priced separately. Everything the peer called L0, L2-admission and L3
is **absent from this table because it is already running**, not because it was forgotten.

### 5.1 Recommended adoption set

**ADOPT (4, ≈5 h, 0 GPU):**

1. **Watermark operation point** — 0.5 h. Highest decision value: the release gate currently passes
   a watermark that misses its own TPR floor (0.615 vs 0.75).
2. **N2 evidence curriculum** — 0.5 h. Highest measured compute ratio (37 % of budget saved).
3. **Extend the verifier manifest to `selfmod_tree.ps1`** — 2 h. The kernel exists; this closes its
   last uncovered scorer, which is what `rsi_readiness.md` §4.7 was actually complaining about.
4. **N4 retrieval value bias, default-off** — 2 h + 0.5 h A/B. The only *measured* recall gain
   (+0.206) and the rule-out of the CE bias.

**ADAPT (2, ≈24 h):** gate wiring/dead-term repair (20 h — the substance behind the manifest
extension; without it the manifest certifies a dead term); retrieval diversity on the real packer
(4 h — an existing, tested selector applied where segments are actually lost).

**PILOT (2, ≈10 h + 4 weeks shadow):** anchored drift monitor (2 h + shadow, no gating);
sealed adversarial generator + coverage (8 h + 1.4 GPU-h).

**HOLD (1):** `H_i` retention diagnostic — offline, audit-only, pending the temporal correlation.

**DEFER (1):** a content-addressed store — at 36 ledger rows and 2 candidate nodes, git + the
existing `runs/<task>/<stamp>/` bundles already carry the identity.

**REJECT (3):** 1+λ elite mutation (empirically unpaid, ethically sealed); attention-bias layer on
the 8B (mechanism in the vendor patch, unreachable from Phoenix, sibling patch already failed);
drone queue (no deployment to queue on — and the queue that is needed already runs).

---

## 6. What is genuinely absent vs what the peer re-described

**Genuinely absent (4 things, and only these — across both trees):**

1. Any **drift statistic with a calibrated null and a horizon α** — zero code in `phoenix/` or
   `phoenix-rsi/`.
2. Any **importance-aware retrieval budget** — the retrieval path has relevance and (in one place)
   diversity, never a value prior.
3. Any **sealed adversarial generator or coverage accounting** — the attacker sees the defender.
4. A **per-segment retention diagnostic** of any kind — nothing reports what the packer drops.

**Present but one file short of complete:** the verifier hash lock covers 14 RSI files and not
`tools/selfmod_tree.ps1`'s scorer. That is a manifest edit, not a missing layer.

**Re-described — and this is the bulk of the proposal:** L0 kernel ← `verifier_manifest.json`
(14 files, refuses on mismatch, live heartbeat `verifier_ok: true`); L1 sandbox ← `selfmod_tree.ps1`
worktree + whitelist + 200 KB cap; L2 gates ← `0.5/0.3/0.2` score + `MinScore 0.75` + 331 tests +
25 min soak + `compute_gate.py` admission control; L2 pre-registration and closed questions ←
`queue.json` `prereg{}` + `closed_questions.json` + `refusals.jsonl`; L3 executor ← `queue.json` +
`rsi_supervisor.ps1` + `spawn_children.ps1` + `heartbeat.json` + per-step timeouts + `max_attempts`
+ 3 crash-recovery drills; L3 validator ← L3 signature rule + `allow_commit: false` + the
supervisor emitting `verdict: KEEP` with `needs_human: false`; L4 working/compressed ←
`context_window_pack` + `hierarchical_memory` + `graphContext` + `cross_context_memory`; L4
attention bias ← `llama_style_adapter_*` in the vendor patch; watermark ← `memetic_watermark.py` +
WSI 7.235 + 15 gates; audit ← `ledger.jsonl` + `runs/<task>/<stamp>/` replay bundles +
`stability_evidence/`; CAS ← checkpoint tags + `kept.patch` + sha-named binaries. **The peer's
"drone queue" is the only term that names nothing — and the queue it gestures at is already
running.**

**The strongest single-sentence summary:** the peer described, layer by layer, a system that is
already built, hash-locked and deciding KEEP/REVERT in the sibling tree; it re-proposed one thing
this project sealed for an ethical reason and measured to be statistically empty (1+λ selection,
p=0.0889); and it got the sign of its one genuinely new idea backwards (carrier entropy marks what
a retrieval compressor *drops*, ρ=+0.708, and is uncorrelated with importance, ρ=−0.046) — while the
four things actually missing cost **about 7 engineer-hours** together and need no GPU.

---

## 7. Cross-reference to `peer_ideas_improved_20261212.md` and resolution of its flagged discrepancy

The sibling document (variant/benefit layer) asked the audit to "re-emit both from one run"
(`peer_ideas_improved_20261212.md:361-363`) because `report.md` and `results.json` differed by 1–2 pp
at λ=1. **Resolved: both files now come from the single run documented in §3.1, and both give
`recall(checkable-value, λ=1, importance) = 0.8308`.** The hashes the sibling cited
(`report.md 052A3A55…6E54C`, `results.json 7191C8FC…266A69`) are the hashes of those two files, so
the 0.845 figure was a pre-fix revision of `report.md` and should be dropped in favour of **0.831**.

One further numeric reconciliation, for exact quoting: the sibling's quartile row
`0.225 / 0.221 / 0.592 / 0.999` comes from an earlier **273-document / 2 794-segment** run; the
canonical 483-document / 4 964-segment run gives **0.221 / 0.228 / 0.591 / 0.999**. The difference
is inside the bootstrap CI and does not change any conclusion; cite the canonical row, or state
which run is meant.

Division of labour, restated: **this file answers "is the peer's proposal sound?"** (§1 mapping,
§2 critique, §3 experiment, §6 absence list). **`peer_ideas_improved_20261212.md` answers "what is
the Phoenix variant, what does it buy, and where does it land?"** — its §1–§6 designs and its
`compute_gate.py` curriculum numbers are the benefit layer for N1, N2, N4, N5 and the watermark
operation point here. Cite both; they should not drift.

---

## 8. Method and limits of this audit

- **Read-only for the product:** no `compile.bat`, no `compile_next.bat`, no `selfmod_tree.ps1`
  invocation, no process or config touched, no git action, no production restart. The only writes
  are this document and the experiment directory `build/tmp/peer_audit_20261212/`.
- **The sibling tree was read, not driven.** `E:\079\v6.0Alixander\phoenix-rsi` was inspected
  read-only (`verifier_manifest.json`, `rsi_config.json`, `closed_questions.json`, `queue.json`,
  `refusals.jsonl`, `ledger.jsonl`, `heartbeat.json`, `README.md`). Its supervisor was **running
  throughout** (pid 48416); nothing was started, stopped, signalled or re-configured, and no
  `--relock` or queue edit was made.
- **A correction was made mid-audit and is recorded in §0:** the first draft inherited a
  "missing" list from `doc/v10.1/rsi_readiness.md` (dated 2026-11-22) without checking the sibling
  tree, and was wrong about L0, L2-admission and L3. The lesson is in the artefact rather than
  hidden: a one-day-old audit is not a current-state document.
- **The experiment** is offline and model-free: 483 documents / 4 964 segments, bailu w2v 2026
  (200d), three retrieval queries, 4 000 within-document permutations, 400 document-clustered
  bootstrap resamples, fixed seed 20261212, ~111 s CPU. It is a **retrieval proxy**, not the
  production packer.
- **Not verified (stated so it is not mistaken for evidence):** whether the RSI `verifier_manifest.json`
  is recoverable from any bundle (only its sha256 is recorded, `rental_bundle_manifest.md:673`);
  live gateway p95 / delivery-rate numbers (quoted from docs, not re-measured); whether the
  production `graphContext` packer uses centroid-, recency- or title-style scoring (the experiment
  covers all three precisely because it is unknown); whether an importance bias survives an
  end-to-end QA eval (needs a QA set, ≈3 h).
- **Effort figures** in §4–§5 are engineering judgement for this codebase, marked as such; the
  measured numbers are §3.2 and the cited documents.
- **Not compiled, not tested, not committed** — per the task's constraints.
