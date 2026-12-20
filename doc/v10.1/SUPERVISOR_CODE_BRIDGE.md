# Supervisor RSI Code Bridge — MVP (deployed and verified)

**Date:** 2026-12-20 (Asia/Shanghai)
**Task root:** `E:\phx_rsi_code_bridge_20261220`
**Code workspace:** `E:\phx_rsi_code_bridge_20261220\workspace` (full physical copy, 67,643 files / 7.77 GB, own `.git`)
**Source head:** `ad0e80595e38455ed7a382bcf962745f141a15e8`
**Production root:** `E:\079\v6.0Alixander\phoenix`
**Deployed supervisor:** `build\tmp\supervisor.ps1` SHA-256
`23f019f3a468e751034fe4884b9de0a5b0f4237f5b2c86a418ce559ac5a58242`

**Final state at handoff**
- Bridge is deployed in production and the production-compatible path was proven
  with one shortGoal (`tr-1-0`): real edit → real build → adoptElite experiment.
- **No B run and no adoption.** The candidate is retained as an experiment.
- **No production source merge.** Production `phoenix_main.exe` and source were
  not rebuilt or replaced; the bridge edits the separate full copy.
- **Supervisor task is Running** (restarted at 15:49:47, pid 103836) after the
  contaminated A5 arm was stopped. Its arguments are explicitly bridge-enabled;
  the script default remains off.
- Gateway was recycled and is healthy on `:5096`; coder is healthy on `:8093`;
  8B is 0. The stuck mission loop is gone (tick 802 stage=deliberate).
- **A5 A/B is paused** after its contaminated A5-ON r1 arm was stopped at
  15:48:37; see §6. The supervisor was restarted only after zero A5 runner
  processes remained.

## 0. Constraints observed

- No 8B was started; 8B count remained 0.
- No push, no commit, no default-on flip. `-CodeBridge` is still an opt-in
  switch; the production scheduled task carries the explicit flags.
- No A-side gates, forced-edit gate, call cap, token cap, or checkpoint. The
  A1.4 free-A harness kept `MAX_CALLS=None` and `MAX_PROMPT_TOKENS=None`.
- One shortGoal was used to prove the production-compatible path.
- No synthetic mainline: the workspace is a copy of the real source at
  `ad0e805`; the production supervisor runs the real `phoenix` repo.
- Coder fix preserved: qwen2.5-coder-1.5b on CPU `:8093`, supervisor
  `manageCoder=True`; task has no `-NoCoder`.
- A5 was paused before production work and resumed later; the pause/resume and
  the contamination caveat are in §6.

## 1. Why the old mission outputs were text-only

This is structural, not a transient provider error.

1. **The mission request had no tool roster.** `main_hub_parts/111_class_gatewayserver.inc`
   computes a hint from `listAgiActions()` at ~1155-1171, then discards it at
   ~2629 (`(void)toolHint;`). The request uses `opts["system_content"] =
   staticPrompt` (~3245); `staticPrompt` is the goal working context, not a
   tool schema. There is no OpenAI `tools` field and no code-edit tool.
2. **Registered actions ≠ tools shown to the model.** Default registration is
   `math, search, computer, goal_advance, replicate, script`
   (`autonomy_stack.cpp` ~1028-1037), plus `logic` because production has
   `logic.enabled=true`. Production `agi.actions=[]` and `mcp.enabled=false`.
   Had the discarded hint been used, it would have named
   `math, search, computer, goal_advance, replicate, script, logic`. The model
   was actually given **no tool schema**. That is why `tr-224-26` says "I have
   no file or shell tools" and is accurate.
3. **Plain text is the only writer.** Non-JSON replies are appended to
   `deliverable.md` (111 ~4106-4615). A printed `FILE/OLD/NEW` or `<bash>`
   remains deliverable prose. For SELF-MOD the gateway also writes
   `runtime_store/peers/<instance>/self_edit.diff` (~4623-4631), but nothing
   applies that file, builds it, or adopts it. `git` stays clean by design.
4. **Code/self-mod completion is suppressed.** `{"done":true}` for
   `codeMission || selfModGoal` is consumed at ~3923-3927 without completing
   the mission.
5. **`adoptElite` did not exist.** Production `supervisor.ps1` had only the
   comment at line 1358: no function, no call, no build/B gate.

### 1.1 Tool roster actually given to the mission model

**Effective roster: empty.** No function/tool schema was sent, and no code-edit
or shell tool was callable as a declared tool. Tool names could occur
incidentally in RAG/plugin-offer text, but that is not an executable roster.

## 2. Bridge implementation

### 2.1 Isolated full-copy harness

- `harness/a1_agent_a1_4.py` is a verbatim copy of the A1.4 free-A harness
  (SHA-256 `7d2a0ab715b35d9e9f762718d16728126b33ea135f38109debda3b5f1d09337c`).
  Reused five-tool loop: `search, outline, read_slice, edit, history`.
- `harness/shortgoal_agent.py` is the same loop with the A1.4 single-flight
  prompt replaced by the shortGoal prompt. It keeps the A1.4 edit implementation
  and has no A-side gates/budgets.
- `harness/bridge_shim.py` copies the existing DeepSeek-1214 shim and adds the
  one thing the tool agent needs: OpenAI `tools`/`tool_choice` forwarding and
  assistant `tool_calls` return. The existing 8082/8199 shims strip those
  fields. It pins `deepseek-v4.1-flash-1214` and uses the existing credentials.
- `harness/run_shortgoal_bridge.py` runs one shortGoal, records steps/usage,
  captures the patch, and builds. It now **starts its own temporary shim** on
  `127.0.0.1:8097` when needed and stops it after the agent run, so no permanent
  service is required.

### 2.2 Build-list fix

`build_candidate.py` initially failed on the current tree for two stale-harness
reasons:

1. The copied cflags used a retired `D:/_phoenix` include path; fixed by using
   the local toolchain metadata.
2. `build/compile_sources.txt` omitted `meme_lineage_host_hook.cpp` (compile.bat
   has it), causing `undefined reference to ...lineageHostHook()` at link.
   Added it. The bridge copy's list now has 74 objects including `main.cpp`.

### 2.3 Supervisor + adoptElite

`workspace/build/tmp/supervisor.ps1` (and the production deploy) adds:

- opt-in params: `-CodeBridge`, `-CodeBridgeRoot`, `-CodeBridgeWorkspace`,
  `-CodeBridgeMaxItems`, `-CodeBridgeBEvaluation`;
- `Invoke-ShortGoalCodeBridge`: routes short SELF-MOD goals to the full-copy
  edit harness, bypassing the mission deliberator;
- `Adopt-EliteCandidate`: calls the evidence gate and writes a ledger entry;
- train-loop branch: when enabled, short goals use the bridge and are not
  assigned to the text mission; `-CodeBridgeMaxItems 0` means all of them.

`adopt_elite.py` requires all of:

- build rc 0, exe exists, SHA-256 matches, build log exists, exe is not the
  production path;
- B evidence with model pin `deepseek-v4.1-flash-1214`, `target_pairs>=4`,
  `valid_pairs>=4`, order control, no A calls during B, no provider error, no
  model violation, `passed=true`/`verdict=KEEP`, and candidate build SHA equal to
  the current exe.

Adoption means `adopted_for_merge_review` only; it never merges production.
The gate self-test is green (build-only experiment, build-fail rejection,
build+B pass fixture, B hash mismatch rejection). The fixtures are not a B
result.

### 2.4 Production deployment

- Backups/rollback live in
  `build\tmp\code_bridge_rollback_20261220\`: original supervisor, new
  supervisor, exact diff, original task XML, new task XML.
- New files: `tools\code_bridge\` (harness + gate + brief).
- Scheduled task action now carries:
  `-No8B -CodeBridge -CodeBridgeWorkspace "E:\phx_rsi_code_bridge_20261220\workspace" -CodeBridgeMaxItems 0`.
  The script's default is still off; the enable is explicit in the task.
- A `runtime_store\long_run\recycle.request` was used to recycle the gateway
  through the wrapper's own child-only path. Old gateway pid 111328 → new pid
  101032 on port 5096; health came back in 21 s. The wrapper only killed its own
  child, never by image name.
- Coder was left unchanged: qwen2.5-coder-1.5b CPU `:8093`, `manageCoder=True`.
  The supervisor was started with `-No8B`; 8B remained 0.
- The supervisor was started at 15:29:40, proved `tr-1-0`, then stopped at
  15:41 to keep A5's resumed perf run clean.

## 3. MVP proof

### 3.1 Isolated full-copy proof (first proof)

ShortGoal: `make the plannedEditCount lround comment exact`.

- Model `deepseek-v4.1-flash-1214`; 6 calls; 129.9 s; 18,712 prompt tokens.
- One successful edit to `replica_trace.hpp` (the first malformed call was
  recovered from); patch +4/−2.
- Build OK: 21.6 s, exe 48,829,579 bytes,
  SHA-256 `360ea6362d5aa599d3926bf72f7512d3bed486bcd096441bc75a2d4f4fa9ca53`.
- adoptElite: build OK, B absent → `experiment`, `B_EVIDENCE_NOT_RUN`.
- Evidence: `runs\mvp_shortgoal_1`, `evidence\mvp_*`.

### 3.2 Production-compatible proof (primary)

**Path:** production `PhoenixSupervisor` → `Invoke-ShortGoalCodeBridge` →
full-copy A1.4 harness → real edit → full build → `Adopt-EliteCandidate`.
The stuck mission deliberator was bypassed for the shortGoal.

- ShortGoal: `clarify the surpriseema expected behaviour in active_inference.cpp`
  (`tr-1-0`).
- Agent: `shortgoal_20261220_152948`; **31 calls**, **270.77 s**; 157,309 prompt
  tokens / 7,462 completion / 2,825 reasoning; stop `done`.
- **Real edits:** 7 successful edits across **2 files**
  (`active_inference.cpp`, `active_inference.hpp`), +30/−0. The patch is
  comments/documentation that make the surpriseEMA seeding, 0.0 sentinel,
  relative-gap sign, and `[0.5, 2.0]` clamp explicit. No text-only suggestion
  was counted.
- **Build:** full 74-object build, **BUILD OK** in **350.6 s**;
  `E:\phx_rsi_code_bridge_20261220\workspace\phoenix_main.exe`,
  **48,829,579 bytes**, SHA-256
  `d489bc5e073af18a3b62090869ca5d2cd13822279c777d96d40c26f3dcd20b2e`.
- **Adoption:** `status=experiment`, `adopted=false`,
  `reasons=["B_EVIDENCE_NOT_RUN"]`, `build_ok=true`, `b_ok=false`,
  `production_merge=false`.
- Evidence (production, archived before the restart re-entered `tr-1-0`):
  `runtime_store\long_run\code_bridge\proof_tr-1-0_20261220_1540\`
  (`a1_final.json`, `a1_steps.jsonl`, `a1_usage.jsonl`, `agent_edit.patch`,
  `build.log`, `candidate_build.json`, `bridge_result.json`, `adoption.json`).
  Task-root copy: `evidence\production_tr-1-0\`; rollback-dir copy:
  `build\tmp\code_bridge_rollback_20261220\proof_tr-1-0\`.
- The supervisor then began `tr-1-1` ("add a test for the empty vector in
  normalizeVector"); it was stopped and preserved as
  `runtime_store\long_run\code_bridge\tr-1-1.partial-154117`.

## 4. Mission loop diagnosis and clearing

The old loop was stuck at **stage=deliberate tick=802** for >4,100 s, with
6 Running missions and 3,365 Failed. The code path is `loopRun` →
`missionDeliberator_`; the stall is an in-flight mission LLM call, not an 8B
issue. Production has `autonomyLoop.missionDelibLock=false` (parallel mission
deliberation) and `mission.llmTimeoutMs=5400000` (90 min), so a slow/hung
mission call can hold the loop for up to 90 min. At the stall the gateway was
also handling many short chat requests on 8082 and was flooded with
`llama-slot-busy` fallbacks.

Clearing without 8B:

- The protected `/api/cognition/autonomy/loop` `stop` returned
  `stopping=true` but did **not** clear the stall (abort did not unblock the
  in-flight call).
- All 6 Running stale missions were reported failed via `/api/mission/report`;
  the persisted state then had 64 Failed / 0 Running.
- A gateway recycle through the wrapper's child-only recycle request
  (`runtime_store\long_run\recycle.request`) cleared the thread and mutex.
  New gateway pid 101032 is healthy; no `[mission-stall]` lines have appeared
  since the restart. At the check between supervisor restarts the loop status
  was `running=false, tickCount=0`.
- 8B stayed 0 throughout; no 8B restart was needed. The reliable non-8B clear is
  a gateway recycle; waiting for the 90-minute per-call timeout might also
  clear it, but was not relied on.

## 5. Adoption / B steps still needed

1. **Wait for a quiet perf window.** No A5/B4/perf run during B.
2. Build a clean baseline from `ad0e805` with the same 74-source list and
   toolchain; save the baseline exe SHA-256.
3. Run the independent B3 reduced schedule (4 valid order-controlled pairs,
   `--target-pairs 4 --suite-parallel 2`), using the candidate binary
   `d489bc5e...` and the clean baseline, with model pin 1214 and no A calls.
4. Write B evidence JSON with:
   `kind="B_EVALUATION"`, `model` and `model_pin="deepseek-v4.1-flash-1214"`,
   `target_pairs>=4`, `valid_pairs>=4`, `order_control=true`,
   `no_a_calls_during_b=true`, `no_provider_error=true`,
   `no_model_violation=true`, `passed=true`, `verdict="KEEP"`,
   `candidate_build_sha256="d489bc5e..."` (exact evaluated binary), and
   `evidence_files`.
5. Run:
   ```powershell
   python tools\code_bridge\tools\adopt_elite.py `
     --build runtime_store\long_run\code_bridge\proof_tr-1-0_20261220_1540\candidate_build.json `
     --b-eval <B_EVALUATION.json> `
     --out <adoption.json>
   ```
   Only build+B pass + matching hash gives `adopted_for_merge_review`.
6. Human merge review remains separate and is not authorized/done. No push.
   Note: these shortGoals are comment/docs edits and may legitimately fail B
   for lack of measurable effect; that result must remain an experiment.

## 6. A5 pause / resume state and caveat

- A5 paused at 15:25 after A5-OFF r1 finished: the orchestrator and active
  A5-ON arm were stopped; completed arms LEGACY r1 and A5-OFF r1 are valid;
  A5-ON r1 was preserved as `A5-ON-r1.partial-152555`. No A5 runner stayed
  active at that point.
- Another agent resumed A5 at **15:33:19** via its own
  `a5_quality_ab_resume.ps1`. That A5-ON r1 overlapped the tail of our
  production bridge run (agent ended ~15:34:19, build ran 15:34:20–15:40:11).
  The build's `main.cpp` took 321.9 s, consistent with contention.
- At **15:48:37** the A5 agent stopped that arm, logged it as contaminated, and
  preserved it as `A5-ON-r1.contaminated-154853`; it was not counted. A/B is now
  paused until the supervisor bridge/build is idle and a clean window exists.
- The production supervisor was restarted at **15:49:47** only after A5 runner
  count was 0. It immediately re-entered `tr-1-0` because the supervisor's
  train counter is in memory; the earlier `tr-1-0` proof remains valid and the
  previous `tr-1-1` attempt remains preserved as `tr-1-1.partial-154117`.
  A5 remains paused so no bridge build overlaps an A5 arm.
- Do not resume A5 until the bridge is idle; rerun the contaminated A5-ON r1
  under a clean window before reporting the 9-arm result.

## 7. Rollback

**Production (all changed files):**

- Stop the supervisor if running.
- Restore `build\tmp\supervisor.ps1` from
  `build\tmp\code_bridge_rollback_20261220\supervisor.ps1.orig`.
- Restore the scheduled-task action from
  `build\tmp\code_bridge_rollback_20261220\task.xml.orig` (or remove
  `-CodeBridge`/`-CodeBridgeWorkspace`/`-CodeBridgeMaxItems` and `-No8B` if you
  want the previous task action exactly).
- Delete the newly added `tools\code_bridge\` directory.
- The production bridge proof lives under `runtime_store\long_run\code_bridge\`;
  archive or remove it as needed.
- No production source, `phoenix_main.exe`, or coder config was changed by the
  bridge. Gateway pid 101032 can remain; if rolling back everything, restart it
  normally after restoring files.

**Code workspace:**

```powershell
cd E:\phx_rsi_code_bridge_20261220\workspace
git checkout -- replica_trace.hpp active_inference.cpp active_inference.hpp
git checkout -- build/tmp/supervisor.ps1
Remove-Item tools\code_bridge -Recurse -Force
```

The candidate binary and run/evidence directories may be deleted with the task
root; do not delete the rollback backup of the production supervisor before a
merge decision.

**A5:** resume progress and partials are preserved. Do not delete
`A5-ON-r1.partial-152555` or the resume log before the A5 result is complete.

## 8. Evidence map

| artifact | path |
|---|---|
| this report | `SUPERVISOR_CODE_BRIDGE.md` |
| full-copy workspace | `workspace\` |
| isolated bridge harness | `harness\` |
| production bridge harness | `build\tmp\code_bridge\` under production (and `tools\code_bridge\` in production) |
| production supervisor backup/diff | `E:\079\v6.0Alixander\phoenix\build\tmp\code_bridge_rollback_20261220\` |
| production task XML (before/after) | `E:\phx_rsi_code_bridge_20261220\deploy\task.xml.bak`, `task.xml.new` |
| proof `tr-1-0` | archived at `E:\079\v6.0Alixander\phoenix\runtime_store\long_run\code_bridge\proof_tr-1-0_20261220_1540\`, `evidence\production_tr-1-0\`, and `build\tmp\code_bridge_rollback_20261220\proof_tr-1-0\`; the live `tr-1-0` run dir was reused by the restarted supervisor |
| gateway recycle evidence | `runtime_store\long_run\gateway_loop.log`, `gateway.log` |
| A5 pause/partial/contaminated | `E:\phx_data\research\side1_ab_20261219\a5_quality_ab_20261220\A5-ON-r1.partial-152555`, `A5-ON-r1.contaminated-154853`, `orchestrator.log` |
| isolated MVP proof | `runs\mvp_shortgoal_1`, `evidence\mvp_*` |

**Not claimed:** no B pass, no adoption, no production source merge, no push,
no 8B, no claim that comment-only shortGoals improve benchmark scores.

---

## 9. Post-handover addendum (2026-12-20 16:44–17:09)

- Process isolation is active: `PhoenixGateway` task owns the gateway
  (child PID 89248, wrapper PID 120100), `PhoenixSupervisor` is PID 58140,
  and the supervisor no longer owns gateway lifecycle. See
  `PROCESS_ISOLATION_FIX.md` and `DEPLOYMENT_20261220_ISOLATION_HOTRELOAD.md`.
- The hot-reload MVP was deployed after this report (binary SHA-256
  `64D4A6F8611F46B28BE40338E59AFC046EA26EB161C02C9D6882FFB2C48EF10C`);
  live config reload was verified. The bridge itself was not changed by that
  deployment.
- `tr-1-0` completed at 16:57 with a source edit and candidate build; `tr-1-1`
  was active under the new supervisor at 17:09. No production source merge,
  adoption, B result, or 8B was produced.
- A5 remains paused; the previous partial/contaminated arms are retained.
  No 8B was started.
