# Combined Merge Verification — module v3 into blockers-repair lane

Date: 2026-12-20 (Asia/Shanghai)
Lane workspace: `E:\phx_rsi_subagent_20261220\lane_blockers_repair\workspace`
Verified commit: `8730594` (`Merge commit '13320b4'`), parents `8b527bf` (repaired
blocker lane: `e40269f` + `08a908c` + harness v2/v3) and `13320b4` (module v3).
Toolchain: `g++ (Rev5, Built by MSYS2 project) 16.1.0`.
No production files/processes were touched; no by-image taskkill was used.

## Source lists regenerated from the current build scripts

`build\combined_prepare_lists.ps1` parses the **current** `compile.bat` /
`compile_gtest.bat` `COMMON_SOURCES` and expands the same globs the scripts use,
so stale pre-merge lists are not reused.

- Main: `main.cpp` + 65 `COMMON_SOURCES` + 8 `module_overrides/*.cpp` = **74 TUs**
  (`build\combined_compile_sources.txt`).
- GTest: 105 `tests/gtest/**/*.cpp` + 23 `test/gtest/**/*.cpp` + 70
  `COMMON_SOURCES` = **198 TUs** (`build\combined_gtest_all_sources.txt`).
- Includes `test/gtest/unit/module/test_phoenix_self_call.cpp`; neither list
  references removed `phoenix_self_call.cpp` or `addons/phoenix_self_addon.cpp`.

## Full combined build + link

Scripts: `build\combined_build_main.ps1`, `build\combined_build_gtest.ps1`
(own object dirs `build\combined_obj_main`, `build\combined_obj_gtest`; outputs
under `build\`; parent root artifacts untouched).

| target | compile | link | output | size (bytes) | SHA-256 |
|---|---|---|---|---|---|
| full `phoenix_main` | 74/74 exit 0 | 0 | `build\combined_phoenix_main.exe` | 50,410,469 | `E09AE6EC98C846EFC81E6B1ACDE638921D69592021D04FCCD21B0614423D3372` |
| full `gtest_runner` | 198/198 exit 0 | 0 | `build\combined_gtest_runner.exe` | 303,333,729 | `4A9F064FD501E13155369EF0C3D7FD944EE10BD52782B0FFACD28187C202CAD2` |

Raw logs: `build\combined_main_build.log`,
`build\combined_main_compile_ok.log`,
`build\combined_gtest_build.log`, `build\combined_gtest_compile_ok.log`
(one parallel `Add-Content` success line raced and was lost; all 198
`COMPILE_EXIT` lines in `combined_gtest_build.log` are 0 and all 198 object
files exist), `build\combined_main_compile.rsp`,
`build\combined_gtest_compile.rsp`, `build\combined_main_link.rsp`,
`build\combined_gtest_link.rsp`.

## Focused combined tests

Runner: root copy `combined_gtest_runner.exe` (distinct name; DLL adjacency for
`poppler.dll` / `python314.dll`; parent `gtest_runner.exe` untouched).
Filter: `PhoenixSelfCallTest.*:PhoenixSelfCallGateway.*:ModuleFactoryRegistry.*:ProductionBlockers.*`

| cwd | exit | result | log |
|---|---|---|---|
| lane root | 0 | **25/25 PASSED** | `build\combined_gtest_focused.log` |
| `C:\Windows\System32` | 0 | **25/25 PASSED** | `build\combined_gtest_focused_system32.log` |

Breakdown: `ModuleFactoryRegistry` 4, `PhoenixSelfCallTest` 14,
`PhoenixSelfCallGateway` 2, `ProductionBlockers` 5. This covers the combined
auth/self-call path (unauthorized fail-closed, internal-token malformed/tampered/
expired, credential cache, gateway binding install/clear, addon routing,
recursion bound, isolated scopes, concurrent calls) and the blocker paths
(runtime-store paths from non-project cwd, executable project-root detection,
expert weight update from non-project cwd, SELF-MOD self-verdict gate,
deterministic llama ownership).

## Live self-call smoke (isolated scratch root, alternate ports)

Because `parseArgs` accepts only `--key=value` (a bare `--key value` pair sets
`key="true"`), the first two scratch invocations with space-separated flags
exited before listening (exit 1 model-path validation, exit 139 before server
start). Corrected invocation used `--key=value` in an isolated scratch project
root `build\smoke_combined_root` (copy of config with scratch `auth.jwtSecret`,
all `autoStart` disabled, scratch `pidFile`; scratch `--base-dir`; dummy
extensionless model blob only to satisfy startup path validation).

Command line of the gateway process (PID 48808, child frontend PID 111196):

    combined_phoenix_main.exe --port=5293 --study-port=5294
      --base-dir=...\build\smoke_combined_root\runtime
      --pid-file=...\build\smoke_combined_root\smoke_combined.pid
      --frontend-enabled=false --disable-watchdog
      --auth-jwt-secret=<scratch secret>

Startup evidence (`build\combined_smoke_gdb.log`):

- `startup-flags usingOllama=false httpLog=true port=5293 studyPort=5294`
- `startup-paths ... projectRoot=...\build\smoke_combined_root`
- `[module_mount] factoryPresence={"adversarialLearner":true,"gatewayServer":true,"gnnGaLearner":true,"personaForestAverager":true,"phoenixSelfCall":true,"redisSynchronizer":true,"reinforcementLearner":true,"snapshotManager":true,"sparkArray":true,"studyEngine":true}`

HTTP results (`build\combined_smoke_result.json`, raw console
`build\combined_smoke_live.log`):

| check | HTTP | evidence |
|---|---|---|
| POST `/api/phoenix/self-call` no token | 401 | `{"ok":false,"error":"unauthorized"}` |
| POST with valid internal token, empty body | 400 | `{"ok":false,"error":"text required"}` |
| POST with valid internal token, text 1 | 200 | `meta.addon="phoenix"`, `meta.module="phoenix-self-call"`, `depth=1`, `nested=true`, `nestedOk=true`, `isolatedSessionId="selfcall:anon:1"` |
| POST with valid internal token, text 2 | 200 | same, `isolatedSessionId="selfcall:anon:2"` |

Both 200 responses contain real nested cognition fields: `agiPlan`,
`emotionTensor`, `inferenceOptions`, `studyLearn`, and
`result.memoryScope="chat:selfcall:anon:1"` / `"chat:selfcall:anon:2"` matching
`result.sessions[0].sessionId` (isolated chat scope; no caller scope touched).

Cleanup: only our own process tree was stopped (PIDs 111196, 48808, 91144);
no listeners remained on 5293/5294. Existing listeners on 5081/8082/8093/8100
kept the same owning PIDs throughout (observed before and after: 119000, 50184,
115348, 104284). Scratch runtime is under `build\smoke_combined_root\runtime`.

## Independent inner tester

One tester agent (`combined-merge tester`, description as required) was spawned
via provider `flu`, model `deepseek-v4.1-flash-1214`. It independently regenerated
both source lists (gtest 198 = 128 test files + 70 common; main 74 = main.cpp +
65 common + 8 overrides), compiled from source and linked both targets:
74/74 and 198/198 exit 0, links exit 0. Its outputs:
`build\combined_tester_phoenix_main.exe` (50,410,469 bytes, SHA-256
`58f99e765ff6cb1e6f28aa78b41a27c96bcbb6d2941befed61be337b8fcba0c6`) and
`build\combined_tester_gtest_runner.exe` (303,306,081 bytes, SHA-256
`5163d72419c42a6d081e3b7c8491b10cd20f5d39acf1be4805991ccdc33a9b06`).
It ran the same 25 focused tests: **25/25 passed, exit 0**, and checked merge
compatibility statically: both parent change sets present, no conflict markers,
no stale removed-file references, inline/header-only self-call symbols with no
duplicate strong definitions, install-if-absent factory registration, additive
fail-closed gateway auth, and blocker repairs intact. It did not start a live
server (it left the live smoke to this verification). Evidence:
`build\combined_tester_summary.json` and `build\combined_tester_*.log`.

## Unresolved

No functional build, link, or test issue. One doc-only mismatch noted by the
tester: `doc/v10.2/phoenix_self_call.md` says the self-call test file has 16
gtests while the merged file has 20 (all 20 passed here). No source change was
made for it.

## Raw evidence index (untracked build artifacts)

- `build\combined_prepare_lists.log`, `build\combined_compile_sources.txt`,
  `build\combined_gtest_all_sources.txt`
- `build\combined_main_build.log`, `build\combined_main_compile_ok.log`,
  `build\combined_main_run_console.log`, `build\combined_phoenix_main.exe`,
  `build\combined_phoenix_main.map`
- `build\combined_gtest_build.log`, `build\combined_gtest_compile_ok.log`,
  `build\combined_gtest_run_console.log`, `build\combined_gtest_runner.exe`
- `build\combined_gtest_focused.log`, `build\combined_gtest_focused_system32.log`
- `build\combined_smoke_result.json`, `build\combined_smoke_live.log`,
  `build\combined_smoke_gdb.log`, `build\combined_smoke_console.log`,
  `build\combined_prepare_smoke.log`
- `build\combined_tester_summary.json`, `build\combined_tester_*.log`,
  `build\combined_tester_phoenix_main.exe`, `build\combined_tester_gtest_runner.exe`
