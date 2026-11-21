# v10.1 — Build / Test Speedup (sidecar measurements)

Status: measured results from the build/test-speedup workstream.  The before/after
build numbers, ccache numbers, sharding numbers and equivalence proofs are final
for this round; only the full-suite sharded wall and a parallel `next` build are
explicitly marked PENDING because they were not completed (see notes).

Environment: Windows, 56 logical cores, 127.9 GiB RAM, g++ (Rev5, MSYS2) 16.1.0,
live gateway on :5096 plus 3 llama-servers (never stopped for these measurements).

## 0. Safety rules observed

- `compile.bat` was **never** run.  It `taskkill`s `phoenix_main.exe` and wipes
  `build\tmp\cc*`, which would disturb the live gateway.
- The only production-shaped build used is the sanctioned sidecar
  `build\tmp\compile_next.bat` (writes `phoenix_main.next.exe`, never
  `phoenix_main.exe`).
- The new tools write to `build\tmp\w_buildspeed\...` and never overwrite
  `gtest_runner.exe`, `phoenix_main.exe` or `phoenix_main.next.exe` unless an
  explicit `-InstallTo <path>` is given.
- Test binaries are started, never rebuilt over the running gateway.  The live
  llama-servers are only touched by tests that probe `/health` (read-only).
- No git commit.  Changes are limited to `tools/`, `doc/v10.1/` and
  `build\tmp\...`.

## 1. Baseline (before)

Method: wall clock with `[Diagnostics.Stopwatch]`, CPU sampled once per second
over `g++`/`cc1plus`/`ld`/`collect2`/`as`, link start detected by first `ld`
appearance, peak working set summed over `cc1plus` processes.  `compile_next` was
run through a timing harness; `compile_gtest` was run through a timestamped
sidecar copy of `compile_gtest.bat` (`build\tmp\compile_gtest_timed.bat`) with
`[TSTAMP]` markers around each phase.

> Note: the `compile_next` baseline was started before the A1 edit landed, so it
> is a **timing-only** measurement.  Its artifact is not used for any functional
> claim and may mix pre/post-edit TUs.

| Phase | Wall | CPU (avg cores) | Peak WS | Notes |
|---|---:|---:|---:|---|
| `compile_next` total (main.cpp + 70 TUs, `-O3`, one g++ invocation) | **37.4 min** (2244.6 s, contended upper bound) | build itself ~1.0 core; box showed 30–36 cores from *other* agents' compilers for most of the run | contaminated (18.3 GB summed) | timing-only, pre-A1 artifact; exit 0 |
| `compile_next` compile (compiler phase) | 2238.8 s | ~1.0 for this build | — | first `ld` sample at 2238.8 s |
| `compile_next` main.cpp unity TU alone | ≈9.0 min (540 CPU-s) | ~1.0 | — | PID 41092, 22:09:11 → ≈22:18:11 (≈24% of the compiler phase) |
| `compile_next` link (`ld`, 47.7 MB exe) | ≈5.7 s | — | — | first `ld` sample 2238.8 s, wall 2244.6 s |
| `compile_next` remaining 61 TUs (estimate) | ≈1699 s | ~1.0 | — | serial remainder; parallelisable per TU |
| `compile_gtest` total (`compile_gtest.bat`) | **2257.5 s = 37.6 min** | 1.09 (single compiler) | 3.58 GB | exit 0; 181 sources, `-O0 -g1` |
| `compile_gtest` conan install phase | 4.1 s | — | — | `[TSTAMP] pre_conan → post_conan` |
| `compile_gtest` pkg-config phase | 0.6 s | — | — | `post_conan → pre_compile` |
| `compile_gtest` compile+link phase (one g++ invocation) | 2251.4 s | ~1.0 | 3.58 GB | `pre_compile → post_gxx`; link occupies roughly the last minute |
| `compile_gtest` output | 279,393,724 B | — | — | `build\tmp\w_buildspeed\gtest_runner.baseline.exe` (00:01:49) |
| gtest serial run, ~270-test unit subset | 20.7–21.3 s | 1 core | — | 268 tests / 37 suites, all PASS |
| gtest serial run, full suite | PENDING (see note) | — | — | **2598 tests / 321 suites** (gtest `# GetParam()` comment lines excluded); partial sample 874 RUNs in ~9.3 min, aborted to free the binary; not used as a baseline |

Baseline smoke checks: `compile_next` and `compile_gtest` are single-compiler
processes; a single cc1plus stayed at ~1.0 core for the first 8 minutes of the
`main.cpp` unity TU (samples taken before any concurrent compiler existed).

### Data-quality caveats (deliberately recorded)

- The 37.4 min `compile_next` wall was measured while other agents' builds ran
  concurrently (the 1 s sampler saw 30–36 compiler cores for most of the run).
  It is an **upper bound** and is labelled "timing-only" because A1's source edit
  landed after the run started.  The compiler-phase CPU split (`main.cpp` ≈541 s,
  rest ≈1699 s, link ≈6 s) is still coherent because this build itself stayed at
  ~1.0 core and its `main.cpp` PID was isolated in the PID monitor.
- The full unfiltered gtest suite was started and stopped after 874/2598 `RUN`
  lines (~9.3 min) to free `gtest_runner.exe` for the coordinated build window;
  it is not a baseline and no number in this document depends on it.
- All before/after build numbers in §2 and the ccache numbers in §4.1 are taken
  from the clean, uninterrupted measurement block (same binary/flags, unique
  output directory) so they are directly comparable.

## 2. Parallel test build (`tools/build_parallel.ps1`)

Design:

1. Resolve the exact same source list as the `.bat` recipe (gtest: all
   `tests/gtest/**/*.cpp` + `test/gtest/**/*.cpp` + `COMMON_SOURCES` + bullet3
   only if vendored; next: `main.cpp` + `build/compile_sources.txt`).
2. Compile every TU as its own `g++ -c` job (`-MMD -MF` dep file, response file
   per TU), with a rolling queue:
   - `-Jobs` concurrent compilers (default `min(24, cores-8)`),
   - longest source first (`transformer_main.cpp` 4.5 MB, `transformer_ollama_*`
     0.9 MB, `frontend_server.cpp` 0.37 MB, ...),
   - RAM guard: do not start a new TU when free physical memory < 8 GiB,
   - exact `.bat` flags/defines/includes (conan cflags/libs files are reused, no
     `conan install` and no `pkg-config` at build time).
3. One link at the end with the same
   `--start-group <conan libs> --end-group` + poppler + python314 + ws2_32 +
   `--wrap,__emutls_get_address` recipe as the `.bat`.
4. Incremental object cache (on by default): objects are reused only while the
   command signature matches **and** every header in the `-MMD` dependency file
   is older than the object.  `-Clean` forces a full rebuild.
5. Opt-in ccache (`-UseCcache`) with a cache bucket keyed by ccache version,
   compiler and flag hash; the link always uses the real `g++`.
6. Reproducibility: `out_sha256` plus a PE-normalised hash (COFF timestamp and
   PE checksum zeroed) so two links of identical objects can be compared.

Before/after (gtest, 181 sources, `-O0 -g1`, same tree, same flags, unique
outputs under `build\tmp\w_buildspeed`):

| Build | Wall | Compile wall | Link wall | Speedup | Notes |
|---|---:|---:|---:|---:|---|
| `compile_gtest.bat` (one g++ invocation, timed sidecar) | **2257.5 s = 37.6 min** | 2251.4 s (compile+link) | ~1 min observed | 1.0x | exit 0; conan 4.1 s + pkg-config 0.6 s; exe 279,393,724 B |
| `build_parallel.ps1 -Target gtest -Mode parallel -Jobs 24` | **304.9 s = 5.08 min** | 259.3 s | 41.6 s | **7.4x** | 181/181 TUs, exit 0, peak summed cc1plus WS 10.58 GB |
| same, warm object cache (incremental) | invalid: tool bug forced a full rebuild (335.8 s) | 286.6 s | 43.5 s | — | see "tool issues" below; expected link-only (~30–50 s) after the fix |
| ccache cold (`-UseCcache -Clean`, empty cache) | 299.3 s | 261.9 s | 34.1 s | 7.5x | 0 hits / 181 misses |
| ccache warm (`-UseCcache -Clean`, populated cache) | **38.1 s** | 3.7 s | 31.8 s | **59.2x** (7.9x vs cold) | 181/181 direct hits, hit rate 1.0; a repeat warm run was 40–55 s (link 33–47 s varies) |

Critical-path detail for the parallel build: 180 of 181 TUs finished in **96 s**
with 24 jobs; the last TU — `transformer_main.cpp` (4.5 MB, `-O0 -g1`) — then
ran alone for **259 s**, followed by the **41.6 s** link.  The build is no longer
bounded by job count or the 181-TU fan-out; it is bounded by one huge TU plus the
single-threaded link.  That is exactly what warm ccache removes (compile 3.7 s),
leaving the link as the floor.

Object-set proof: two independent warm-ccache builds into separate output
directories produced **181/181 byte-identical `.o` files** (`0` differing
SHA-256).  Both linked executables have exactly the same size (279,331,250 B) but
different raw/normalised hashes, i.e. the objects are reproducible and the
**linker output is not** (PE timestamp/checksum zeroing is not sufficient here);
so the tool reports hashes but must not use hash equality as a correctness gate.

Per-TU data is written to `<OutDir>\logs_gtest_parallel_*\per_tu_seconds.csv`.

## 3. Parallel test run (`tools/run_gtest_parallel.ps1`)

Design:

- Sharding strategy 1 — native gtest:
  `GTEST_TOTAL_SHARDS=N` + `GTEST_SHARD_INDEX=i`.  GoogleTest honours these at
  run time; `--gtest_list_tests` intentionally ignores them, so coverage is
  checked from the per-shard JSON output, not from the list.
- Sharding strategy 2 — automatic suite-group fallback: suites are bin-packed
  by test count into N `--gtest_filter="Suite1.*:Suite2.*:..."` groups when the
  native run does not cover every test exactly once (or when `-ShardMode suite`
  is requested).  Suite groups also keep fixed-path tests of the same suite in
  one process.
- Each shard writes gtest JSON (`--gtest_output=json:...`) and a console log.
- Aggregation: union of per-test results, PASS/FAIL/SKIP counts, duplicates,
  missing/extra, shard exit codes.
- `-Prove` runs one serial reference and the sharded run, then writes
  `shard_proof.json` + `shard_proof.md` and `aggregate.json` and exits nonzero
  unless everything matches.

Equivalence criterion (all must hold):

1. identical suite set,
2. identical test-name set (no missing, no extra),
3. identical per-test PASS/FAIL/SKIP status,
4. no test appears in two shards,
5. same test count,
6. identical exit semantics (serial exit 0 ⇔ every shard exits 0).

Measured — final run on the parallel-built test binary (271 tests, 38 suites;
the tree gained 3 tests since the earlier smoke runs):

| Run | Shards | Serial wall | Sharded wall | Speedup | Equivalent | Artifact |
|---|---:|---:|---:|---:|---|---|
| native (final, `gtest.parallel.exe`) | 8 | 19.92 s | **7.12 s** | **2.80x** | **yes** | `build\tmp\w_buildspeed\gtest_shards_20261122_001850\shard_proof.{json,md}` |
| native (earlier smoke, 268 tests) | 4 | 20.66 s | 8.94 s | 2.31x | yes | `build\tmp\speedup_smoke\gtest_shards_20261121_221542\shard_proof.{json,md}` |
| native (earlier smoke, 268 tests) | 8 | 20.94 s | 7.94 s | 2.64x | yes | `...\gtest_shards_20261121_221616\shard_proof.{json,md}` |
| native (earlier smoke, 268 tests, first attempt) | 8 | 21.33 s | 8.71 s | 2.45x | no (1 flake) | `...\gtest_shards_20261121_221454\shard_proof.{json,md}` |

The final proof file records `identical_suites=true`, `identical_test_set=true`,
`duplicate_tests=[]`, `missing_in_parallel=[]`, `extra_in_parallel=[]`,
`identical_statuses=true`, `exit_semantics_ok=true`, `equivalent=true`, for the
same binary and filter (`*Autonomy*:*Mission*:*Study*:*Population*:*Summon*:*Memetic*:*TinyExpert*:*Expert*`).
Example (final run):

```json
{
  "shards": 8, "sharding_mode": "native-env",
  "serial":   {"wall_seconds": 19.92, "tests": 271, "suites": 38, "exit": 0},
  "parallel": {"wall_seconds": 7.12,  "tests": 271, "suites": 38, "exit_max": 0},
  "speedup": 2.80,
  "identical_suites": true, "identical_test_set": true,
  "identical_statuses": true, "duplicate_tests": [],
  "exit_semantics_ok": true, "equivalent": true
}
```

### Known flake (documented, not hidden)

`AutonomyLoopTest.AutonomyLoopTicksWithoutExternalIterate` is timing-sensitive:
it sleeps 2600 ms and requires the heartbeat loop (intervalSec=1) to have run at
least one cycle.  Under an 8-shard run it once failed:

```
test_autonomy_loop.cpp:97: Failure
Expected: (status["result"].value("iteration", 0)) >= (1), actual: 0 vs 1
the heartbeat must run the cycle with no external iterate calls
```

Same binary, same 8-shard configuration, immediate rerun: PASS and fully
equivalent; the 4-shard proof also passed.  This is a test-design timing
dependency (wall-clock sleep vs a worker thread), not a sharding correctness
bug.  Mitigation used here: rerun the sharded proof; longer-term the test should
poll with a deadline instead of a fixed 2.6 s sleep.  Other timing-sensitive
tests in the same family (`RestartsAfterEstopBreaksLoopThread`,
`EstopKillsRunningAutonomyLoop`) are candidates for the same treatment.

### Full suite (2598 tests / 321 suites)

Full-suite serial execution was started and observed at 874/2598 `RUN` lines
after ~9.3 min before it was stopped to release `gtest_runner.exe` for the
priority build window; that is **not** a completed baseline and is not used for
any speed claim.  A 16-shard `-ShardMode suite` coverage run was started on the
parallel-built binary (correct inventory: 2598 tests) but **aborted** after a
few minutes: a single test (`ActiveInferenceProtocol.NoRunawayConstantReward`)
took **82 s**, and stopping the remaining shards left a partial JSON with a
null suite name that tripped the aggregator (`ContainsKey(null)`); the harness
needs a partial-JSON guard.  The full-suite sharded wall is therefore PENDING
and not claimed.  What the attempt did establish: at 16 shards the wall is
dominated by individual long tests (≥82 s), not by the 2598-test fan-out, so the
full-suite speedup ceiling is ~serial/82 s unless those long tests are themselves
split or parallelised.

## 4. Evaluations (measured, no restructuring without a win)

### 4.1 ccache

A sidecar ccache 4.13.6 binary is available at
`build\tmp\ccache\mingw64\bin\ccache.exe`; `build_parallel.ps1 -UseCcache`
wires it only into the per-TU compile jobs (never the link), with
`CCACHE_DIR` bucketed by compiler+flags, 10 GiB max, compressed.  The link stays
on the real `g++` so the cached object set and the final link are comparable.

Measurement matrix (gtest, 181 TUs, same unique output directory/flags):

| Case | Wall | Compile | Link | ccache hits/misses | Speedup vs baseline |
|---|---:|---:|---:|---:|---:|
| cold cache, `-Clean` | 299.3 s | 261.9 s | 34.1 s | 0 / 181 | 7.5x |
| warm cache, second `-Clean` build | **38.1 s** | 3.7 s | 31.8 s | **181 / 181** direct hits, rate 1.0 | **59.2x** |
| warm cache, repeat run | 40–55 s | 4.4–4.5 s | 33–47 s | 181 / 181 | ~50x |

Interpretation: ccache does not help the cold build (as expected — every TU is a
miss and the compiler cost is unchanged); it turns a rebuild of the 181-TU test
suite into **link + cache extraction**, so the whole warm test build is now
dominated by the single-threaded link (32–47 s), not compilation.  This is the
best lever for "tests keep growing" iterations, provided the changed TUs are
recompiled by `build_parallel` first (the incremental object cache is meant to do
that; see the tool issues below — it currently has a dep-file parsing bug).

Reproducibility check: two independent warm-ccache builds produced 181/181
byte-identical objects, but their linked exes (same size, 279,331,250 B) had
different hashes, so ccache is object-reproducible while `ld` is not.

### 4.2 Precompiled headers

Proposed PCH: `gtest/gtest.h` + the stable STL/OpenCV/nlohmann/sqlite headers
used by nearly every test TU, force-included with `-include pch.h` and built with
the exact same flags (the unity headers must match or GCC silently ignores the
PCH).  Measurement: compile N representative TUs with and without the PCH, same
`-O0 -g1`, and compare wall + `cc1plus` CPU.

Measured (force-included PCH: gtest + STL + `nlohmann/json` + OpenCV core +
sqlite3, built with the exact `compile_gtest.bat` flags; PCH build 8.2 s,
163.8 MB; A/B on representative TUs, best of 2, same `-O0 -g1`):

| TU | no PCH | with PCH | Saved |
|---|---:|---:|---:|
| `test\gtest\unit\autonomy\test_prompt_split.cpp` | 7.76 s | 5.53 s | 2.23 s (28.8%) |
| `addons\ThePlugInForSecurity\security_core.cpp` | 22.38 s | 20.66 s | 1.72 s (7.7%) |

Adoption criterion was >20% total compile wall saved.  The measured sample is
mixed (28.8% on a small TU, 7.7% on a medium one; the 4.5 MB
`transformer_main.cpp` is not a good PCH target because its own headers dominate
and are not in the PCH), and the 164 MB PCH must be loaded by every compiler
(24 jobs → I/O/RAM pressure).  Decision: **not adopted**; keep
`build\tmp\w_buildspeed\measure_pch*.ps1` as an opt-in experiment.  ccache warm
is the better lever for the same goal.

### 4.3 Splitting the unity TU (2–4 TUs)

`main.cpp` is an 8 KB generated hub that `#include`s 117 `main_hub_parts/*.inc`
files (1.23 MB total) and compiles as one translation unit.  The incs are
**contiguous line-range fragments of the original main.cpp**, e.g.:

- `000_section_before_config.inc` starts with the system/library includes,
- `001_struct_config.inc` defines `struct Config`,
- `111_class_gatewayserver.inc` opens `class GatewayServer` and is continued by
  `116_section_tail.inc`, which closes the class, defines its out-of-line
  members and (at the end) `main()`.

Consequences:

- Mechanical splitting at an inc boundary does **not** produce a compilable TU:
  each fragment depends on declarations, helper functions and macros defined by
  earlier fragments in the same TU (anonymous namespaces, `static` helpers,
  include-order-dependent macro state such as `AI_OUTSIDES_LINK_MODE`,
  `HAVE_LMDB`, package defines).
- A safe 2–4 way split requires headerizing the shared types (`Config`,
  `RuntimeState`, ... , `GatewayServer`) and moving definitions into real
  `.cpp` files, i.e. a structural change with ODR/link-order risk, not a build
  flag change.
- Upper bound on the win: if `main.cpp` is `T_main` and the remaining TUs are
  `T_rest`, the current build is `T_main + T_rest` (serial single invocation).
  A perfect split into `k` equal parts gives
  `max(T_main/k, T_rest) + link`; the win is capped by the main-TU share and the
  single-threaded link.
- Measured inputs: main.cpp is ≈540 CPU-s of the 2239 s compiler phase (≈24%),
  so the other ~61 TUs are ≈76% (≈1699 s) of the compile CPU and are
  parallelisable without touching the unity TU.  A parallel object build of the
  same sources would (model) land at `max(T_main, T_rest/N) + link` ≈
  `max(540, 1699/24) + 6` ≈ 546 s ≈ 9.1 min with N=24 — a ≈4.1x projection.
  Splitting main.cpp into 4 equal parts would model at
  `max(135, 71) + 6` ≈ 141 s, but that is the risky refactor.  These are
  projections from measured per-TU time, not yet a measured parallel `next` build.
- Decision: do not restructure now.  Revisit only if the measured `main.cpp`
  share is large and a prototype split compiles with the PE-normalised hash
  unchanged on a representative subset.

### 4.4 Tool issues found (routed to the owner of `build_parallel.ps1`)

1. **Incremental object cache never hits.**  `Test-NeedCompile` finds the
   response-file dependency separator with `$txt.IndexOf(':')`.  A MinGW `.d`
   line starts `E:/.../object.o: E:/.../source.cpp ...`, so the first colon is
   the drive colon; every dependency path becomes garbage and every TU is
   reported dirty.  Symptom: `compile: 181 TUs (0 up-to-date)` on the second
   consecutive build.  Fix: use the first `': '` (colon+space) after the target,
   or regex `^.*?\.o:\s(.*)$` after stripping `\`-newline continuations.  The
   owner is the ccache agent; this document does not edit that file.
2. **Wrong parallel CPU metric.**  The scheduler samples `$t.Proc.CPU`, which is
   the `g++` driver (near-zero); the child `cc1plus` does the work.  The cold
   parallel build reports `cpu_avg_cores=0.02` and the warm ccache build
   `65.75` (from other processes).  Fix: sample the `cc1plus` process tree, as
   the baseline mode already does.
3. **PE-normalised hash is not a reproducibility gate.**  Zeroing the COFF
   timestamp and PE checksum is not enough here: two links of byte-identical
   objects had the same size but different raw and normalised hashes (the
   object set itself was 181/181 identical).  Keep the hash for auditing; do
   not fail a build on hash mismatch.
4. **Partial JSON guard needed in `run_gtest_parallel.ps1`** when shards are
   aborted: a null suite name reached `Hashtable.ContainsKey` and threw.  Fixed
   in `tools\run_gtest_parallel.ps1` by skipping entries with a null suite or
   test name.

## 5. Top-3 remaining bottlenecks

1. **One giant translation unit is now the critical path** — parallelising the
   gtest build took it from 37.6 min to 5.08 min, but 180/181 TUs finished in
   **96 s** and the last one (`transformer_main.cpp`, 4.5 MB, `-O0 -g1`) then
   ran alone for **259 s** (85% of the build wall).  For the main build the
   analogue is the `main.cpp` unity TU (≈541 s, ≈24% of the serial compiler
   phase).  Warm ccache removes the compile cost (3.7 s compile), so the
   remaining low-risk lever is caching; the structural lever (split
   `transformer_main.cpp` / headerize `main.cpp`) is a refactor with real
   include-order/ODR risk (4.3).
2. **Single-threaded link** — linking the 279 MB test executable costs **32–47 s**
   and is the floor of every warm rebuild (warm ccache wall 38–55 s is mostly
   link).  There is no lld in the MSYS2 toolchain here; candidate levers are
   `-g0`/less debug info in the test build, a smaller test binary, or a faster
   linker.  The same link is 6 s for the 48 MB `phoenix_main.next.exe`, so this
   is test-binary-specific.
3. **Test-run residual: longest test and shard startup** — the 271-test unit
   subset is 2.80x faster at 8 shards (19.92 s → 7.12 s), bounded by the slowest
   tests (6 s) and ~1 s per-shard process startup; more shards gave no further
   win.  In the full 2598-test suite a single test
   (`ActiveInferenceProtocol.NoRunawayConstantReward`) takes **82 s**, so the
   full-suite sharded wall can never drop below ~82 s without splitting that
   test.  The timing-sensitive heartbeat test remains a known flake under load.

## 6. Reproduction

```powershell
# 0) one-shot measurement block used for all §2/§4.1 numbers (unique outputs only)
pwsh -File build\tmp\w_buildspeed\run_measurement_block.ps1 -Root (Get-Location) -Jobs 24 -Shards 8

# 1) gtest baseline: timestamped sidecar copy of compile_gtest.bat, unique exe
pwsh -File build\tmp\speedup\measure_gtest_phases.ps1 -Label baseline_gtest_bat `
     -Bat build\tmp\compile_gtest_timed.bat -OutDir build\tmp\w_buildspeed
#    (compile_gtest_timed.bat links build\tmp\w_buildspeed\gtest_runner.baseline.exe;
#     it never touches the root gtest_runner.exe)

# 2) parallel test build (cold objects)
pwsh -File tools\build_parallel.ps1 -Target gtest -Mode parallel -Jobs 24 `
     -Clean -OutDir build\tmp\w_buildspeed

# 3) parallel test run + equivalence proof (same parallel-built exe)
pwsh -File tools\run_gtest_parallel.ps1 -Prove -Shards 8 `
     -Filter '*Autonomy*:*Mission*:*Study*:*Population*:*Summon*:*Memetic*:*TinyExpert*:*Expert*' `
     -Executable build\tmp\w_buildspeed\gtest.parallel.exe `
     -OutDir build\tmp\w_buildspeed

# 4) full suite (2598 tests): suite groups keep fixed-path suites in one process
pwsh -File tools\run_gtest_parallel.ps1 -Shards 16 -ShardMode suite `
     -Executable build\tmp\w_buildspeed\gtest.parallel.exe `
     -OutDir build\tmp\w_buildspeed

# 5) ccache variants (same cache dir)
pwsh -File tools\build_parallel.ps1 -Target gtest -Mode parallel -Jobs 24 -Clean `
     -UseCcache -CcacheDir build\tmp\w_buildspeed\ccache_dir -OutDir build\tmp\w_buildspeed
pwsh -File tools\build_parallel.ps1 -Target gtest -Mode parallel -Jobs 24 -Clean `
     -UseCcache -CcacheDir build\tmp\w_buildspeed\ccache_dir -OutDir build\tmp\w_buildspeed
```

## 7. Artifacts

- Tools: `tools\build_parallel.ps1` (owner: ccache agent),
  `tools\run_gtest_parallel.ps1` (this workstream).
- Baseline: `build\tmp\w_buildspeed\baseline_gtest_bat_20261121_232414.{json,log}`,
  `build\tmp\w_buildspeed\gtest_runner.baseline.exe` (279,393,724 B).
- Parallel build: `build\tmp\w_buildspeed\gtest.parallel.summary.json`,
  `build\tmp\w_buildspeed\gtest.parallel.exe` (279,331,250 B),
  `build\tmp\w_buildspeed\logs_gtest_parallel_*`.
- ccache: `build\tmp\w_buildspeed\ccache_dir`,
  `build\tmp\w_buildspeed\w3\obj_gtest` (object-set comparand).
- Equivalence proof (final, 271 tests / 8 shards):
  `build\tmp\w_buildspeed\gtest_shards_20261122_001850\shard_proof.{json,md}`.
- Earlier smoke proofs: `build\tmp\speedup_smoke\gtest_shards_*\shard_proof.{json,md}`.
- Measurement block: `build\tmp\w_buildspeed\run_measurement_block.ps1`;
  PCH experiment: `build\tmp\w_buildspeed\measure_pch.ps1`.
- This document: `doc\v10.1\build_test_speedup.md`.

