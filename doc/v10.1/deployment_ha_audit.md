# Deployment / HA combination audit — what the 649-endpoint matrix really covers

Status: **read-only audit.** No production restart, no `compile.bat`, no git commit,
no service touched. Every number below is either re-derived from the checked-in
generator/tests or read from an existing artifact under `build/`. Nothing here was
produced by running the product.

Date: 2026-11-24. Scope: `E:\079\v6.0Alixander\phoenix` (the project docs live under
`phoenix/doc/`; the repository-root `doc/` contains only `external_dataset_index.json`).

> **2026-11-24 P0 update (test-only):** G1/G3/G6 below are now addressed by
> `doc/v10.1/deployment_matrix_oracle_fix.md`. Headline: the honest oracle drops
> from the legacy 541/649 to **325/649**; **216** false-ready configs now fail
> (648 model statuses across aarch64 `bpu` and hybrid `gpu` cells), and the data
> path is a hash-seeded 12-class sample + the 3 smoke configs. The full matrix
> suite is bounded at **~97 s** (timeout 300 s) but stays out of the green gate
> until the product fixes the backend selection/readiness probe (324 expected
> failures).

## 0. Verdict

1. **The "thousands of combinations" figure is real, but it is test-case volume,
   not configuration diversity.** The deployment space is exactly **649**
   configurations (`3·3·3·3·2·2·2 + 1`), turned into **1,947** parameterized gtest
   instances (649 × 3 suites; `conan_abi_gcc16.md:243` counts the same suites as
   **1,952** including the standalone cases). The "4148 tests" claim in
   `doc/v7.0/v7.0.md:268` is `含 649 部署配置 × 3 的参数化矩阵` — that is where the
   recollection of "thousands" comes from.
2. **The 649 is inflated.** Metadata is stripped before the configs are written
   (`tools/generate_model_deployment_matrix.py:196`), and the `gateway` axis is
   never used when building a record (`build_matrix_entry` passes `current`, not
   `gateway`). The 649 dumped files collapse to **175 unique JSON documents**, and
   to **61** unique documents once URL ports are normalized. The `connection` axis
   is synthetic: no gRPC or WebSocket transport exists anywhere in the runtime.
3. **Real data-path coverage is 3 configurations — and after `PHOENIX_TEST_FORCE_LOCAL`
   they are behaviorally the same configuration.** `runRoundTripReport(...)` is
   called with `maxRuns = 3` and a 120 s budget
   (`test_deployment_matrix_endtoend.cpp:387,427-430,526`), and the sorted config
   list means the three are always `model_deployment_0001..0003`. The three reports
   are byte-for-byte equivalent (concept variance `0.0058`, PNG `142,089 B`).
   Effective distinct data-path coverage: **1**.
4. **The 541/649 "local-ready" number is not backend evidence.** `status()["backend"]`
   is a constant model name (`video-encoder`, `audio-encoder`) for all 649 configs,
   and the tests only assert it is non-empty. On an x86_64 Windows host,
   `arch=aarch64` configs declare `localBackend=bpu` yet **`video_encoder` still
   reports `ready=true`**; only `audio_encoder/decoder` correctly fail closed
   (108 configs). So a nonzero part of the matrix passes on a host that cannot run
   the declared backend. (The `gpu` cells are not provably false — they are simply
   unverified, because no status field distinguishes "GPU provider active" from
   "CPU ONNX model loaded".)
5. **Remote / server-client / non-CPU backends are effectively untested.** 567 of
   648 configs contain at least one `remote` record, but every test forces
   vision/speech to local (`PHOENIX_TEST_FORCE_LOCAL=1`, 487/649 configs actually
   rewritten); the only remote test is a *negative* one (empty URL ⇒ not ready).
   `server-client` placement appears in no generated config at all.
6. **The matrix is not in the standard regression gate.** The wide gcc16 regression
   runs with `--gtest_filter=-DeploymentMatrix*` (`conan_abi_gcc16.md:254`) because
   the suites hung for 2 h per shard before the 2026-11-22 fix; they are treated as
   "integration tests … run in an isolated window". Coverage is therefore
   *conditional*, not continuous.
7. **HA is covered by a separate, small evidence set, not by the matrix**: 6
   `RuntimeSupervisor.*` gtests and a 6-case supervisor/wrapper rehearsal
   (`ops_hardening.md:230-241`). There is no cross-product between deployment
   configuration and failure injection.

## 1. The requirement as written

### 1.1 Deployment placement requirement

`doc/v7.0/model_deployment.md` §0 ("部署原则", lines 54-58):

> 三个部署单元（aheadModule、GNN+MemeBarrier、Backend）可以合并到单机（默认
> all-local 场景），也可以分布到不同主机/边缘设备，复用现有
> `--<model>-placement local|remote|auto|server-client` 机制。

The four placements (`local`, `remote`, `auto`, `server-client`) are specified at
`model_deployment.md:62-79`; the local backend set is `cpu / gpu / bpu / js / auto`
(lines 63-70). The fail-closed requirement is stated at lines 71-76: *"if the
required model files (`.onnx`, `.bin`) or runtime are missing, the model returns an
empty result and a clear error instead of a deterministic statistical fallback."*

`AGENTS.md` restates the acceptance criterion in behavioural terms:

> This preserves the fail-closed, multi-deployment behavior described in
> `doc/v7.0/model_deployment.md`: any module can run on the host, a remote edge box,
> the X5, or the client, and Phoenix still has a working image/audio <-> concept
> bridge when no accelerator is present.

### 1.2 The enumerated space and the claimed count

| item | value | source |
|---|---|---|
| documented space | 649 endpoints | `doc/v7.0/model_deployment.md:394-398` |
| formula | `3·3·3·3·2·2·2 + 1` | `tools/generate_model_deployment_matrix.py:5-13,38-45` |
| generated configs on disk | 649 files | `config/deployment_matrix/model_deployment_0001..0649.json` |
| parameterized gtest instances | 1,947 (649 × 3 suites) | `test_deployment_matrix_endtoend.cpp:687-690,744-747,780-783` |
| suite size as counted by the ABI gate | 1,952 cases | `doc/v10.1/conan_abi_gcc16.md:243` |
| total suite claim | 4,148 tests, incl. `649 部署配置 × 3` | `doc/v7.0/v7.0.md:268` |
| matrix wall-clock expectation | `~15 分钟` | `doc/v7.0/testing_methodology.md:102` |

### 1.3 HA requirement

There is **no explicit "high availability" SLA or uptime number** anywhere in
`doc/`. The availability requirement is expressed as a process-topology contract in
`doc/process_topology_and_restart.md`:

- three processes (llama `:8082`, gateway `:5080`, frontend `:5081`), probed by
  pid/listener only — *"禁止 `curl .../health`"* (lines 11-13);
- a supervisor that *"对网关做独立崩溃恢复和可选 RSS 上限"* and **never** kills a
  live llama (lines 15-22, 47);
- `main.services.gateway.maxRssMb` (default 2048) as an RSS *fuse*, explicitly
  "不是泄漏修复" (line 66);
- restart contract: `resumeMissions` must stay `false`, three dirty mission IDs are
  deny-listed (lines 63-68).

Supporting evidence for HA is small and separate from the deployment matrix:

| HA evidence | what it proves | path |
|---|---|---|
| 6 `RuntimeSupervisor.*` gtests | checkpoint round-trip, dirty-mission refusal, builtin deny-list, `RestartDeadGatewayLeavesLiveLlama`, `RssFuseGatewayOnlyAndNoHealth`, reject corrupt checkpoint | `tests/gtest/unit/runtime_supervisor/test_runtime_supervisor.cpp` |
| 6-case rehearsal (22:38:47 → 22:40:41, `allPass=true`) | healthy no-recycle, single 3 s stall tolerated, boot watchdog + gdb capture + recycle, 3-stall recycle exactly once, port rotation, 8B death log | `doc/v10.1/ops_hardening.md:230-241`; raw in `build/tmp/ops_hardening_20261123/evidence/` |
| supervisor policy tests | pid/listener probing, RSS fuse policy | `tools/test_phoenix_supervisor_policy.py`, `tools/run_host_supervisor_unit_tests.ps1` |

### 1.4 What the requirement is *not*

The recalled phrasing "config keys × OS × toolchain × artifact bytes" does **not**
match the implementation. The generator's seven axes are deployment **config keys**
only. There is no OS axis, no compiler/toolchain axis, no model-artifact/bytes axis,
no host-count axis and no failure-injection axis. See §2.3.

## 2. How combinations are generated

### 2.1 The seven axes, and what each one actually does at runtime

`tools/generate_model_deployment_matrix.py:38-45`:

```python
CURRENTS   = ["host", "edge", "x5"]          # 3  -> only base_ip() of remote URLs
GATEWAYS   = ["host", "edge", "x5"]          # 3  -> never passed to build_record(); INERT
ARCHS      = ["x86_64", "aarch64", "hybrid"]# 3  -> localBackend cpu / bpu / gpu
CONNECTIONS= ["http-json", "grpc", "websocket"]# 3 -> port + path only; no transport switch
LLM_PLACEMENTS    = ["local", "remote"]      # 2
VISION_PLACEMENTS = ["local", "remote"]      # 2  -> server-client/auto absent
SPEECH_PLACEMENTS = ["local", "remote"]      # 2
```

| axis | values | effect on the produced JSON | effect on runtime |
|---|---|---|---|
| `current` | host / edge / x5 | remote `url` host (`base_ip`, lines 86-91) | which HTTP host is contacted |
| `gateway` | host / edge / x5 | **none** — `build_matrix_entry` passes `current` to `build_record` (lines 153-166) | none |
| `arch` | x86_64 / aarch64 / hybrid | `localBackend` = `cpu` / `bpu` / `gpu` for local records (lines 94-101) | backend selection |
| `connection` | http-json / grpc / websocket | port (`default_port`, 48-63); `method` stays `http-json` for vision/speech and `llamacpp` for llm (78-83) | **none** — no gRPC/WS code path exists |
| `llm` placement | local / remote | `placement` (+ remote record) | model factory branch |
| `vision` placement | local / remote | `placement` (+ remote record) | model factory branch |
| `speech` placement | local / remote | `placement` (+ remote record) | model factory branch |

`grep grpc|websocket` over `model_deployment.cpp` and the whole main-app TU list
returns **no transport implementation**; `method` is a free-form string
(`model_deployment.hpp:105`) and only `RemoteModelClient::call` (HTTP) exists
(`model_deployment.cpp:395`).

### 2.2 Collapse analysis (measured on the 649 dumped configs)

| stage | count | how measured |
|---|---|---|
| documented endpoints | 649 | generator formula |
| dumped config files | 649 | `config/deployment_matrix/*.json` |
| unique after stripping `_metadata` | **175** | JSON-normalize + hash |
| unique after normalizing URL ports | **61** | same, port → `:PORT` |
| configs that ever execute encode/decode | **3** | `maxRuns=3`, reports in `build/deployment_matrix_runs/` |
| behaviorally distinct data-path configs | **1** | the 3 are `0001..0003`, force-local collapses them |

Duplicate multiplicities of the 175 unique documents: 3 (×162 documents), 9 (×9),
27 (×3), 1 (×1). The three 27×-duplicated documents are the three fully-local
backend variants (cpu / bpu / gpu), each replicated across the 3×3
`current × gateway` grid that has no runtime effect.

`_metadata` is inserted for every matrix entry (lines 160-165) and then removed
before the file is written (`cfg.pop("_metadata", None)`, line 196; same at line
258 for the single-config path). **The dumped corpus therefore cannot tell which
axis produced which file** — only `localBackend`, the remote URL and the port
survive as implicit axis labels. The status report inherits this blindness: its
`original_deployment` has no `arch` / `connection` / `gateway` fields.

### 2.3 Axes that the requirement implies but the matrix does not enumerate

| missing axis | plausible values | why it matters | current coverage |
|---|---|---|---|
| OS | Windows 11 x64, Ubuntu x64, RDK X5 aarch64 Linux | the app is Windows-only today; the RDK build is a separate script, not the matrix | 1 OS for the matrix |
| toolchain | MinGW g++ 16, MSVC cl, clang-cl, clang++ (mingw), Linux g++/clang, aarch64 g++ | ABI/link differences are the historical failure class (`emutls` shim, `_GLIBCXX_DEBUG` link failure) | 1 compiler for `phoenix_main.exe`; 1 (MSVC+CUDA) for the GPU llama-server |
| artifact / bytes | GGUF Q4_K_M / Q3 / F16, ONNX present/absent, BPU `.bin` present/absent, decoder present/absent | fail-closed is *defined* on artifact presence (`model_deployment.md:71-76`) | 1 artifact set (all present) |
| host count / topology | 1 host, 2 hosts, 3 hosts, client+server | the whole point of placement | remote hosts are `127.0.0.1:port` stubs that are never contacted |
| failure mode | llama down, matrix service down, remote 500, gateway kill, RSS fuse | that is the HA requirement | only "empty URL ⇒ not ready" + separate supervisor tests |
| load / workload | cold start, chat turn, mission tick, 4 concurrent, 30 min soak | backend selection is exercised under one workload only | 1 synthetic 224×224 gradient + 1 s PCM |

## 3. Audit table — dimension → coverage → evidence

"Coverage" = what the test actually *asserts*, not what it enumerates.

| # | dimension | enumerated | actually asserted | real coverage | evidence path |
|---|---|---|---|---|---|
| D1 | all 649 configs load / round-trip JSON | 649 | `toJson()` not discarded, has `vision` + `speech` | **649 / 649 (100 %)** | `test_deployment_matrix_endtoend.cpp:250-269`; `test_deployment_matrix_load_all.cpp:63-78` |
| D2 | status instantiates models | 649 | 4 models non-null; `status()["backend"]` non-empty | **649 / 649**, but `backend` is a constant model name ⇒ oracle is vacuous | `test_deployment_matrix_endtoend.cpp:276-364,707-742`; report `build/deployment_matrix_runs/37616_*/deployment_matrix_status_report.json` |
| D3 | hardware/backend actually selected | 649 | `ready` flag only; no backend identity check | **541 ready / 649**, of which 108 (aarch64 × speech-local) correctly not-ready; **bpu-video falsely ready on x86**, gpu unverified | same report; see §5 G1 |
| D4 | image encode→decode data path | 649 | concept size 128, finite, non-zero, variance > 1e-6, PNG decodes to 224×224 non-flat | **3 / 649 (0.46 %)**, all behaviorally identical | `test_deployment_matrix_endtoend.cpp:433-457`; `.../deployment_matrix_image_roundtrip_report.json` |
| D5 | audio encode→decode data path | 649 | size 128, finite, non-zero, PCM variance > 1 | **3 / 649 (0.46 %)** | lines 459-483; `.../audio_roundtrip_report.json` |
| D6 | combined image+audio data path | 649 | as D4+D5 | **3 / 649 (0.46 %)** | lines 545-553; `.../endtoend_report.json` |
| D7 | remote placement, real endpoint | 567 configs with ≥1 remote record; 324 vision-remote, 324 speech-remote, 324 llm-remote | nothing: `ForceLocalGuard` forces local in all round-trip/status tests (`487/649` rewritten) | **0 / 567 (0 %)** | `test_deployment_matrix_endtoend.cpp:203-243,277,375`; `forced_local:true` in report |
| D8 | remote failure mode | — | empty URL ⇒ `ready=false`; **skipped** if no remote config | **1 negative case** | lines 560-625 |
| D9 | `server-client` placement | 0 generated | — | **0 %** | `LLM/VISION/SPEECH_PLACEMENTS` lists have no `server-client` |
| D10 | `auto` placement | 1 (the 649th default only) | same weak status path | **1 config** | `default_all_auto()`, generator lines 169-183 |
| D11 | `bpu` local backend | 216 configs carry `arch=aarch64`; 189 have ≥1 local module | `ready` only | **0 executed**; audio fail-closed, video false-positive | report re-analysis; `config/deployment_matrix` |
| D12 | `gpu` local backend | 189 configs with `arch=hybrid` + local module | `ready` only | **0 executed** (no GPU provider asserted) | same |
| D13 | `connection` = grpc / websocket | 216 + 216 configs | URL port only | **0 % — no transport exists** | `grep grpc/websocket` over app TUs: 0 hits |
| D14 | config→dimension traceability | 649 | — | **0 %** — `_metadata` stripped on write | generator line 196 |
| D15 | OS / toolchain / artifact variants | 0 | — | **0 %** | §2.3; one `build/compile_sources.txt` compiler |
| D16 | HA: gateway crash / restart | — | 6 gtests + 6 rehearsal cases | **6 + 6 cases**, not crossed with D1-D10 | `runtime_supervisor` tests; `ops_hardening.md:230-241` |
| D17 | HA: llama down / RSS fuse / remote 500 during a chat or mission | — | supervisor-level only | **partial** (fuse + no-health in gtest; llama-down rehearsal case 03/04 covers boot/stall, not mid-turn) | `test_runtime_supervisor.cpp:RssFuseGatewayOnlyAndNoHealth` |
| D18 | regression-gate inclusion | 1,947 parameter cases | wide run excludes `DeploymentMatrix*` | **excluded** from the 2,520-test wide gate | `conan_abi_gcc16.md:243-262` |
| D19 | matrix runtime cost | — | status 3.9 s / load-all 8.6 s post-fix (previously 2 h hang ×2 shards) | runtime fine, but hangs are a known failure class | `crash_and_test_fixes.md:376-377` |

## 4. Coverage / gap numbers

| metric | value |
|---|---|
| documented configurations | 649 |
| parameterized test instances | 1,947 (doc counts 1,952 incl. standalone) |
| unique configurations (metadata stripped) | 175 (27 % of 649) |
| unique configurations (transport port normalized) | 61 (9.4 % of 649) |
| configurations receiving a real encode/decode round-trip | **3 (0.46 %)**, all equivalent to 1 |
| configurations with a real remote endpoint contacted | **0 (0 %)** |
| configurations with a real BPU/GPU execution | **0 (0 %)** |
| configurations exercising `server-client` | **0 (0 %)** |
| connection-axis configs whose transport exists | **216 / 648 (33 %)** — only `http-json` |
| "local-ready" as reported | 541 / 649 (83.4 %) |
| "local-ready" that is backend-honest | **not provable from the report** — 216 aarch64 configs declare `bpu`, and only the 108 speech-local ones fail closed; the remaining bpu-video cells report ready on an x86_64 host |
| OS variants | 1 |
| app toolchains | 1 (MinGW g++ 16.1.0) |
| artifact variants | 1 (all files present) |
| HA scenarios crossed with deployment configs | 0 |
| matrix inclusion in the standard gate | no (`-DeploymentMatrix*`) |

## 5. Gaps — top 5 (plus one medium addendum)

### G1 — CRITICAL: the matrix's pass oracle is not evidence

- `status()["backend"]` is a constant (`video-encoder` / `audio-encoder`) for all
  649 configs; the tests only assert `!empty()` (`test_deployment_matrix_endtoend.cpp:734-741`).
- On x86_64 Windows, `arch=aarch64` + vision-local (`localBackend=bpu`) reports
  `video_encoder.ready = true`; the sibling audio BPU path correctly reports false.
  A matrix that passes on hardware it cannot run is worse than no matrix.
- Impact: the 541/649 headline overstates readiness; a regression that makes the
  video factory ignore `localBackend` would not be caught.

### G2 — CRITICAL: the remote/transport half of the matrix is never executed

- 567/648 configs contain a remote record; all of them are rewritten to local in
  every data-path test (`forced_local:true` on 487 files), and the single remote
  test asserts only the *absence* of a server.
- `connection ∈ {grpc, websocket}` (432 configs, 2/3 of that axis) has **no
  implementation**; `method` never leaves `http-json`/`llamacpp`.
- Impact: "any module can run on a remote edge box" is unverified at the data-path
  level; timeout, auth header, 500-handling and URL/path construction are untested.

### G3 — HIGH: the data path is capped at 3, and those 3 are the same cell

- `maxRuns=3` + 120 s budget + alphabetical iteration ⇒ always `0001..0003`, all
  local/cpu after force-local. No `gpu`, `bpu`, `auto`, `server-client`, no
  decoder-missing, no artifact variants.
- Impact: 646 of 649 configs have exactly the same evidence as config 0001.

### G4 — HIGH: the matrix is outside the regression gate and twice hung the suite

- `--gtest_filter=-DeploymentMatrix*` in the wide run; the suites blocked shards
  s05/s07 for 2 h each until the 2026-11-22 watchdog + cached-probe fix
  (`crash_and_test_fixes.md:320-383`).
- Impact: the 1,947 cases are "runnable", not "run on every change"; the coverage
  claim decays silently.

### G5 — HIGH: no OS / toolchain / artifact / failure dimension

- One OS, one app compiler (MinGW g++ 16.1.0), one artifact set, one synthetic
  workload. The historical failure classes in this repo are exactly
  ABI/toolchain (`_GLIBCXX_DEBUG` link failure, gcc-13 vs gcc-16 conan skew,
  `emutls` shim) and artifact absence (fail-closed semantics).
- Impact: the requirement's "many deployment combinations" is under-modelled; the
  combinations that have actually broken this project (compiler ABI, missing model,
  dead service) are not in the 649 at all.

### G6 — MEDIUM: dimension attribution is destroyed on write

- `_metadata` popped before writing (generator line 196) ⇒ a failing config cannot
  be traced to `arch`/`connection`/`gateway`; the status report cannot be sliced by
  dimension. This is why §2.2 had to reconstruct the axis assignment from file
  order.

## 6. Ranked plan — test the high-value combinations first (not all thousands)

Principle: replace one giant synthetic lattice with (a) a *small* pairwise covering
array over the dimensions that actually vary behaviour, and (b) hard oracles that
assert the selected backend, not a status string.

A greedy pairwise covering array over the six dimensions below needs **45 cases**
to cover all **399 value-pairs** of the **18,000**-point full cartesian product
(computed for this document with a deterministic greedy set-cover). That is the
recommended target shape: 45 cells with strictly broader dimension coverage than
649 configs.

Proposed axis model (6 axes, 18,000 combinations):

| axis | values |
|---|---|
| toolchain | win-mingw-gcc16, win-msvc-cl, win-clang-cl, linux-gcc13, linux-clang18, rdk-aarch64-gcc |
| placement | all-local, llm-remote, vision+speech-remote, server-client-vision, all-remote, auto |
| backend | cpu-onnx, gpu-onnx, bpu, unavailable |
| artifact | all-present, onnx-missing, bpu-bin-missing, decoder-missing, gguf-missing |
| failure | none, llama-down, matrix-down, remote-500, kill-gateway |
| workload | cold-start, chat-1, mission-tick, concurrent-4, soak-30min |

### P0 — this week (test-only, no product change, no restart)

| # | action | why | effort | acceptance |
|---|---|---|---|---|
| 1 | **Make the oracle backend-honest**: assert `status()` reports the *selected* backend (`bpu`/`gpu`/`cpu`/`remote`), and make `ready` require the corresponding artifact/runtime. Re-run `AllConfigsProduceStatusReport`. | G1 | 0.5 d | aarch64/gpu cells report not-ready on x86; 541 drops to a defensible number |
| 2 | **Stratified sampling instead of "first 3"**: pick one config per behavioural class (`arch × any-local placement`, 3×4 = 12 classes + remote classes), hash-seeded for stability, and run the data path on all sampled cells. | G3 | 0.5 d | ≥ 12 distinct classes get D4/D5 evidence |
| 3 | **Real remote stub in-test**: an in-process HTTP server returning deterministic 128-d vectors; un-force local for the sampled remote cells; assert encode→decode round-trip, 5 s timeout behaviour, and a 500 response. | G2 | 1 d | ≥ 1 positive remote data path per modality; 0 hangs |
| 4 | **Keep `_metadata` in the dumped corpus** (or write a sidecar index `0001 → (current,gateway,arch,connection,placements)`). | G6 | 0.2 d | every report row is attributable to an axis value |

### P1 — next (covers the HA half of the requirement)

| # | action | why | effort | acceptance |
|---|---|---|---|---|
| 5 | **Failure injection crossed with placement**: llama down mid-turn, matrix service down, remote 500, `kill-gateway` during a mission tick; assert fail-closed + supervisor recycle within a bounded time (reuse the ops-hardening harness). | G5 / D16-D17 | 1.5 d | 5/5 injected failures produce the documented contract (no silent fallback) |
| 6 | **Artifact-state cells**: `onnx-missing`, `bpu-bin-missing`, `decoder-missing`, `gguf-missing` — assert a clear error and an empty result, not a statistical fallback (`model_deployment.md:71-76`). | G5 | 1 d | 4/4 states fail closed with a named error |
| 7 | **`server-client` and `auto` placement cells** (2 of 4 documented placements are absent). | D9/D10 | 0.5 d | both placements have one data-path test each |

### P2 — toolchain / OS (see §7; each PoC is ≤ 30 min and uses `-fsyntax-only` first)

| # | action | why | effort |
|---|---|---|---|
| 8 | clang++ (MinGW target) PoC on the same 72-TU list, `-fsyntax-only` then one real link. | cheapest second compiler: same libstdc++/Itanium ABI as the conan gcc16 packages | 0.5–1 d |
| 9 | MSVC `cl` PoC on one TU (`matrix_respawn_policy.cpp`) + its gtest. | proves whether the MSVC ABI path is viable at all before any dependency rebuild | 1 d |
| 10 | Linux g++ PoC on the portable module set + their gtests (no gateway/drogon/poppler/Python). | makes CI OS-independent and validates the RDK path | 1–2 d |
| 11 | aarch64 g++ cross-compile of the matrix subset against `build/rdk-sysroot`. | the only way to get real `bpu` coverage | 1–2 d |

### P3 — replace, don't extend

12. Retire the 649-config sweep as the *primary* coverage instrument: keep it as a
    slow nightly "enumeration/parse" suite (D1) and make the 45-cell pairwise array
    the per-change gate. Rationale: 1,947 cases give 1 distinct data path; 45
    pairwise cells give all 399 pairs across 6 axes.

## 7. Toolchain matrix

### 7.1 Current state (measured / verified)

| component | toolchain | evidence |
|---|---|---|
| `phoenix_main.exe` (71 TUs + `main.cpp` unity over 117 `.inc`), `-std=c++20 -O3`, 279 MB exe | **MinGW g++ 16.1.0** (MSYS2) | `g++ --version` → `16.1.0 (Rev5, MSYS2)`; `compile.bat:331-336`; `build/compile_sources.txt`; `build_test_speedup.md:104` |
| gtest runner (181 TUs, `-O0 -g1`) | MinGW g++ 16.1.0 | `build_test_speedup.md:46,104`; `build/gtest_all_sources.txt` (181) |
| conan dependency graph (30 binaries: drogon, opencv 4.5.5, protobuf, openssl, sqlite3, lmdb, redis++, gtest, …) | gcc, **profile now `compiler.version=16`**; was gcc-13 ABI, rebuilt in an isolated home | `build/conan_home/profiles/default`; `doc/v10.1/conan_abi_gcc16.md:1-14,92-105` (gate: 1035 targeted + 2519/2520 wide) |
| CPU `llama-server.exe` (7.7 MB) used by `compile.bat` | MinGW gcc/g++ via CMake + Ninja (`build-gcc`) | `llama_server_mods/build_llama_server.bat:9,86-104`; `outsides/llamacpp/build-gcc/bin/llama-server.exe` |
| GPU `llama-server.exe` (3.1 MB) used by the long-run supervisor | **MSVC (VS 17 2022) + CUDA 13.5 / nvcc**, `GGML_CUDA=ON` | `outsides/llamacpp/build-cuda/CMakeCache.txt` (`CMAKE_GENERATOR=Visual Studio 17 2022`, `CMAKE_CUDA_COMPILER=.../v13.5/bin/nvcc.exe`, `GGML_CUDA:BOOL=ON`); `tools/supervisor_longrun.ps1:391-421` |
| embedded Python / poppler | MSVC-built import libraries consumed by MinGW (`python314.lib`, `poppler-cpp.lib`) | `compile.bat:331` |

**Build cost, measured (contended upper bound, `build_test_speedup.md:41-46,104-105`):**

| build | serial | parallel |
|---|---|---|
| `phoenix_main` (main.cpp + 70 TUs, `-O3`, one g++ invocation) | **37.4 min** (2,244.6 s) | projected ≈ 9.1 min at `-Jobs 24` (§306); `main.cpp` alone ≈ 9.0 min |
| `gtest_runner` (181 TUs, `-O0 -g1`) | **37.6 min** (2,257.5 s) | **5.08 min** (304.9 s, 7.4×) |
| link only | 5.7 s | 41.6 s (parallel object build) |
| `-fsyntax-only` on `main.cpp` (all production flags) | **30.6 s** | — |

The 30.6 s syntax-only number is the key cheap probe: any candidate compiler can be
screened on the real `main.cpp` + 117 `.inc` unity TU in well under a minute, with
no link and no dependency rebuild.

### 7.2 Alternative toolchains — breakage, cost, PoC

Legend: **measured** = in this repo; **EST** = engineering estimate, not measured.

| # | toolchain | ABI / deps | what breaks (concrete) | expected build-time cost | PoC scope (≤ 30 min) |
|---|---|---|---|---|---|
| T0 | **MinGW g++ 16.1.0** (baseline) | Itanium, libstdc++ (existing conan gcc16 packages) | nothing; this is the only path with evidence | 37.4 min serial / ≈ 9 min at 24 jobs (app); gtest 37.6 min / 5.08 min | — |
| T1 | **MSVC `cl`** for the main app | MSVC ABI ⇒ all 24 C++/C conan packages must be rebuilt (drogon, opencv, protobuf, openssl, …) | (a) `emutls_once_compat.cpp` is MinGW-specific by construction: `__asm__("__emutls_v._ZSt11__once_call")` labels + `-Wl,--wrap,__emutls_get_address` (`compile.bat:331`); must be `#ifdef`-excluded and the whole gcc-built-drogon reason disappears only after a full MSVC drogon rebuild. (b) `-Wa,-mbig-obj` (GNU as) has no `cl` equivalent → `/bigobj`; the Cython-generated `transformer_main.cpp` (4.7 MB) is the risk. (c) 10 `__attribute__` uses in 2 files (GNU-only). (d) `__asm__` in the shim + `#include <unistd.h>` under POSIX guards. (e) Windows-only APIs are *fine* (1,198 drogon refs, 252 `HANDLE` refs, 9 `windows.h` files) — the Windows surface is not the problem, the ABI is. | one-time dep rebuild **EST 60–180 min**; app build **EST 15–35 min** (`/MP`) | `cl /c /std:c++20 /EHsc /bigobj` on `matrix_respawn_policy.cpp` + its gtest TU; then `-fsyntax-only`-equivalent on `main.cpp` |
| T2 | **clang-cl** | MSVC ABI (reuse T1's dep rebuild) | same MSVC-ABI dependency set as T1; `__asm__` labels rejected in MS mode; `-Wa,-mbig-obj` unsupported (needs `-mbig-obj`); otherwise the cleanest MSVC-ABI compiler and the best diagnostics | same one-time dep cost as T1; compile **EST 0.6–0.9× MinGW** | `clang-cl /c` on the same single TU; compare diagnostics with T1 |
| T3 | **clang++ (MinGW target, libstdc++)** | Itanium + libstdc++, ABI-compatible with the conan gcc16 packages ⇒ **no dependency rebuild** | (a) `-Wl,--wrap,__emutls_get_address` needs GNU ld/GNU-flavoured lld — available in MSYS2 clang, so the existing shim likely still links; (b) `-Wa,-mbig-obj` may need `-mbig-obj`/`-fno-lto`; (c) GNU `__attribute__` and `__asm__` labels are accepted by clang; (d) 4 `_popen` sites / 5 winsock files are Windows-API, unaffected | **EST 0.7–0.9× MinGW, zero dep rebuild** — cheapest second compiler | `clang++ -std=c++20 -fsyntax-only` on `main.cpp` with the production flags (reuse `build/tmp/ops_hardening_20261123/syntax_only.rsp`), then one real link into `build/tmp/` |
| T4 | **Linux g++ / clang (portable subset)** | Itanium, system libstdc++/libc++ | The gateway (drogon, 9 files / 1,198 refs), poppler `.lib`, `python314.lib`, `windows.h`/`HANDLE`/`CreateProcess`/winsock/`_popen`/`_putenv_s` are all excluded. Portable set: `matrix_respawn_policy.hpp`, `mission_lifecycle.*`, `sparse_block_matmul.*`, `graph_diffusion_summarizer.*`, `emotion_system.*`, `phoenix_config.hpp`, `json_safe.hpp`, `active_inference.*` (plus `emutls` shim excluded). | **seconds per TU**, link of the portable set **EST < 2 min** | compile the 8 portable modules + 3 of their gtests under WSL/Ubuntu g++ 13 and clang 18 |
| T5 | **aarch64 g++ cross** | aarch64 Linux, sysroot already present | needs `build/rdk-sysroot` + a cross g++ (not installed); BPU headers (`dnn/hb_dnn.h`) only exist on-device; `rdk_x5_bpu.cpp` must be excluded or stubbed | **EST 5–15 min** for the matrix subset once a cross toolchain exists | cross-compile one portable TU against `build/rdk-sysroot` |

Not viable / not recommended: **standalone clang++ with the MSVC target** (needs the
MSVC dep rebuild *and* rejects GNU asm), **MSVC + CUDA for the app** (nvcc only ever
compiles the llama.cpp kernels; the app has no CUDA code — keep CUDA in the separate
`build-cuda` llama-server), and **32-bit or ARM32 builds** (no requirement, no
artifacts).

### 7.3 PoC plan (ordered, each bounded, no `compile.bat`, no restart)

All PoCs write only under `build/tmp/` and never touch `phoenix_main.exe`.

1. **P0 — establish the cheap gate (30 min).** Re-run the existing
   `-fsyntax-only` recipe and record its wall time as the per-compiler baseline:
   `build/tmp/ops_hardening_20261123/syntax_only.rsp` (30.6 s measured). This is the
   yardstick for T1/T2/T3.
2. **P0 — T3 clang++ MinGW (30 min).** `clang++ @build/tmp/.../syntax_only.rsp
   -fsyntax-only`; if clean, compile + link one *linkable* unit
   (`matrix_respawn_policy.cpp` + `test_matrix_respawn_policy.cpp`) into
   `build/tmp/poc_clang/`. This proves the Itanium path without a dep rebuild.
3. **P1 — T1/T2 MSVC (1 day, includes installing VS Build Tools + LLVM — an
   environment change that needs owner approval).** Start at the *leaf*: compile
   `matrix_respawn_policy.cpp` with `cl /std:c++20 /EHsc /bigobj`, then
   `clang-cl`; only if both pass consider the Cython TU. Do **not** rebuild conan
   for MSVC until the leaf compiles.
4. **P1 — T4 Linux portable set (1 day).** Create a `compile_portable.sh`-style
   list of the 8 portable modules and compile them with WSL `g++-13` and
   `clang++-18`; run the 3 gtests that do not need drogon/Python.
5. **P2 — T5 aarch64 cross (1–2 days).** Install/provide the aarch64 cross g++,
   compile one portable TU against `build/rdk-sysroot`, then the matrix subset.
6. **Decision rule.** Adopt a second compiler only if (a) the leaf TU + its gtest
   pass, and (b) the full `main.cpp` syntax-only gate passes, and (c) the measured
   build cost is within 1.5× of baseline. Otherwise keep MinGW as the only
   supported app compiler and use Linux-cross only for the portable modules.

### 7.4 Constraints to keep

- The GPU llama-server must stay on **MSVC + CUDA** (`build-cuda`): nvcc + MSVC is
  the vendor-supported path and the 3.1 MB binary is currently the production GPU
  server (`supervisor_longrun.ps1`). The app itself has no CUDA code.
- The CPU llama-server stays on MinGW (`build-gcc`) because `compile.bat` rebuilds
  it from the same GCC that builds the app, and the vendor patch stack is verified
  against it.
- Any future MSVC migration must delete/bypass `emutls_once_compat.cpp` and the
  `-Wl,--wrap` flag *together* — they are one mechanism (the shim exists only
  because conan's drogon was built with MinGW emulated TLS; see the file header).

## 8. Method and limits

What was done: read the generator, the two matrix test files, the two report
directories under `build/deployment_matrix_runs/`, the config dump (649 files,
hashed and re-analysed), `compile.bat`, `conanfile.txt`, the conan profile, both
llama-server `CMakeCache`/binaries, and the relevant v7.0/v10.1 docs; probed the
installed compilers (`g++ 16.1.0`; **no `cl`, no `clang` on PATH**).

What was **not** done: no build, no `compile.bat`, no test run, no service start or
stop, no git commit. Therefore:

- the `541/649` and `3` figures are read from the **2026-11-22 11:20** run, not
  re-measured today;
- the false-ready finding comes from that report's own `status()` payloads;
- all build-time numbers for alternative toolchains are labelled **EST** and are
  not measured;
- the 45-cell pairwise array was computed here but has not been instantiated as a
  test suite.

## Appendix A — evidence index

| artifact | path |
|---|---|
| generator (formula, axes, port/method tables) | `tools/generate_model_deployment_matrix.py` |
| 649 dumped configs | `config/deployment_matrix/model_deployment_0001..0649.json` |
| end-to-end matrix tests | `tests/gtest/unit/autonomy/test_deployment_matrix_endtoend.cpp` |
| load-all smoke tests | `tests/gtest/unit/autonomy/test_deployment_matrix_load_all.cpp` |
| deployment record tests | `tests/gtest/unit/autonomy/test_model_deployment.cpp` |
| last full matrix reports | `build/deployment_matrix_runs/37616_704964575187800/*.json` |
| status summary (541 ready) | `build/deployment_matrix_runs/37616_704964575187800/deployment_matrix_status_summary.json` |
| round-trip summaries (3/3/3) | `.../deployment_matrix_{image,audio}_roundtrip_summary.json`, `.../deployment_matrix_endtoend_summary.json` |
| watchdog + 2 h hang post-mortem | `doc/v10.1/crash_and_test_fixes.md:320-383` |
| matrix excluded from wide gate (1,952 cases) | `doc/v10.1/conan_abi_gcc16.md:243-262` |
| build-time measurements | `doc/v10.1/build_test_speedup.md:41-46,104-105` |
| supervisor/ha rehearsal | `doc/v10.1/ops_hardening.md:230-241` |
| supervisor tests | `tests/gtest/unit/runtime_supervisor/test_runtime_supervisor.cpp` |
| process topology / restart contract | `doc/process_topology_and_restart.md` |
| deployment requirement | `doc/v7.0/model_deployment.md` §0, §Concepts, §Helper Tools |
| "thousands" claim origin | `doc/v7.0/v7.0.md:268`; `doc/v7.0/testing_methodology.md:102` |
| MinGW TLS/ABI shim | `emutls_once_compat.cpp:1-6`; `compile.bat:331` |
