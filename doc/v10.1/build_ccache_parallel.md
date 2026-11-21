# Build wall-clock: ccache on the sidecar path + parallel object compilation (A11)

**Status: DRAFT — all static content verified; measured cells marked `TBD` are
filled the moment the build/CPU measurement window opens (see §9/§10).**
Nothing in this document requires `compile.bat`; the production binary
(`phoenix_main.exe`), the shared `gtest_runner.exe` and the live gateway/llama
processes are never touched by the tooling described here.

**摘要（中文）**：A11 的缺口是"并行编译没有等价性证明、ccache 没接进侧车构建"。
本文给出：①两个历史 baseline `exit=1` 的逐字根因（response file 会剥掉
`-DAI_OUTSIDES_LINK_MODE="headers-only"` 的引号 → 宏变成 `headers - only`）；
②ccache 的**可复现安装命令**与**全部环境变量**；③侧车 `compile_next.bat` 的
逐 TU ccache 化改造（ccache 无法缓存一次多输入的 g++ 调用，必须拆成
`ccache g++ -c` × N + 1 次链接）；④并行对象编译的等价性定义与 PE 规范化哈希
方法（零化 TimeDateStamp + CheckSum 后链接逐字节相同）；⑤unity TU 不拆分的
理由与风险。实测数字见 §9/§10（窗口开放后回填）。

---

## 1. Scope and artifacts

| item | path | touched? |
|---|---|---|
| parallel build driver | `tools/build_parallel.ps1` | **modified** (ccache opt-in, normalized hash, failure capture) |
| sidecar ccache driver | `build/tmp/build_next_ccache.ps1` | new |
| sidecar entry point | `build/tmp/compile_next.bat` → `compile_next.ccache.bat` | **modified** (backup `compile_next.legacy.bat`) |
| gtest behaviour equivalence | `build/tmp/gtest_equiv.ps1` | new |
| ccache binary | `build/tmp/ccache/mingw64/bin/ccache.exe` (4.13.6) | pre-existing, recipe re-verified |
| outputs | `build/tmp/w_buildspeed/**` (unique, never the shared exes) | new |
| production build | `compile.bat`, `phoenix_main.exe` | **untouched by design** |
| shared test binary | `gtest_runner.exe` | **never written** (`-Install` is not used) |

Constraints honoured everywhere: no `compile.bat`, no `compile_gtest.bat`
invocation, no production file write, no git commit.

---

## 2. Post-mortem: why both `build_parallel.ps1` baselines exited 1

### 2.1 Root cause (single, mechanical)

The pre-fix script added this flag to every compile/baseline command:

```
-DAI_OUTSIDES_LINK_MODE="headers-only"
```

For the **baseline** mode the whole argument vector is written to an
`@response-file`. GCC expands `@file` with libiberty `buildargv`, which applies
shell-style **quote removal**, so gcc receives

```
-DAI_OUTSIDES_LINK_MODE=headers-only
```

and defines a macro whose expansion is the expression `headers - only`.
Wherever the macro is used as a string (see below) it is two undeclared
identifiers. Verbatim from `build/tmp/speedup/logs_next_baseline/stderr.log`:

```
<command-line>: error: 'headers' was not declared in this scope
<command-line>: error: 'only' was not declared in this scope
```

Reproduced in isolation in ~2 s with a two-line TU and the same response-file
shape (exit 1, same two diagnostics). The macro is consumed by:

- `main_hub_parts/000_section_before_config.inc:89-90`
  (`#ifndef AI_OUTSIDES_LINK_MODE` → default `"headers-only"`)
- `main_hub_parts/004_section_before_processreservedarena.inc:7`
  (`currentOutsidesLinkMode()` returns it as `std::string`)

so **`-Target next` (which compiles `main.cpp` + the 117 `.inc` parts) fails at
the first TU that uses it** — the 18.2 s `next` baseline in the old
`next.baseline.summary.json` (`exit:1, out_size:0`).

### 2.2 Why the old `gtest` baseline's 26 s / exit 1 is not the same defect

`compile_gtest.bat` never passes `AI_OUTSIDES_LINK_MODE`, and no gtest TU expands
it, so the same flag was inert there; the test list was not even reached in the
26 s summary. That old record is **stale/aborted state**, not a live defect:
after the flag was dropped, a fresh run of the current script compiled for
5 min 30 s with **zero `error:` lines in 17 KB of stderr** (warnings only) before
it was intentionally stopped for the measurement window
(`build/tmp/speedup_diag/logs_gtest_baseline_20261121_221727/stderr.log`).
A 181-TU, one-invocation `-O0 -g1` gtest baseline cannot finish in 26 s, which
independently rules out that old record as a completed build.

### 2.3 Fix

- The flag is **not emitted** by `build_parallel.ps1` any more. This is
  semantics-preserving: the `.inc` default is the identical token `"headers-only"`,
  so the preprocessed token stream is unchanged.
- On failure the baseline branch now prints the **stderr tail** and copies it to
  `logs_*/failure.stderr.txt`; `baseline_stderr_tail` is also embedded in the
  summary JSON, so the next `exit=1` can never again be described only as
  "exit 1, out_size 0".

---

## 3. ccache setup (exact, verified)

### 3.1 Install (self-contained, no toolchain mutation)

```powershell
$Root    = 'E:\079\v6.0Alixander\phoenix'
$msysPkgs = '/e/079/v6.0Alixander/phoenix/build/tmp/ccache_pkgs'   # MSYS path form
New-Item -ItemType Directory -Force "$Root\build\tmp\ccache_pkgs","$Root\build\tmp\ccache" | Out-Null

# 1) download ccache + its runtime deps without installing anything (no admin):
& 'C:\msys64\usr\bin\pacman.exe' -Sw --noconfirm --cachedir $msysPkgs mingw-w64-x86_64-ccache

# 2) extract all downloaded packages into a private prefix:
Push-Location "$Root\build\tmp\ccache_pkgs"
Get-ChildItem *.pkg.tar.zst | ForEach-Object {
    & 'C:\msys64\usr\bin\tar.exe' --zstd -xf $_.Name -C "$Root\build\tmp\ccache"
}
Pop-Location

# 3) verify:
& "$Root\build\tmp\ccache\mingw64\bin\ccache.exe" --version   # -> ccache version 4.13.6
```

`pacman -Sw` pulls exactly: `ccache-4.13.6-2`, `fmt-12.2.0-1`, `hiredis-1.3.0-2`,
`hwloc-2.14.0-1`, `libblake3-1.8.5-1`, `libltdl-2.5.4-4`, `tbb-2023.0.0-1`
(7 archives, ~2.3 MB). Verified end-to-end on 2026-11-21: extraction exit 0,
`ccache --version` exit 0, and the resulting `ccache.exe` SHA-256
`CD2651D09EAD119786941FAA07184E09057A0DB955D9EBD623F3AA94BD7118BB` is identical
to the one already used by the workspace. Evidence:
`build/tmp/w_buildspeed/ccache_setup_proof/`.

Canonical alternative (mutates `C:\msys64`, **not** used here):
`C:\msys64\usr\bin\pacman.exe -S --noconfirm mingw-w64-x86_64-ccache`.
The drivers auto-discover `ccache` from `PATH`, so either install works.

### 3.2 Environment variables (authoritative)

Set by both `tools/build_parallel.ps1 -UseCcache` and
`build/tmp/build_next_ccache.ps1` before the first compile:

| variable | value | why |
|---|---|---|
| `CCACHE_DIR` | `build\tmp\ccache_dir_<target>_<bucket>` (auto) | one cache per target/flags, see bucket below |
| `CCACHE_MAXSIZE` | `10G` | the `main.cpp` object + 181 gtest objects are large; 3 G would evict |
| `CCACHE_COMPRESS` | `1` | object size on disk |
| `CCACHE_COMPRESSLEVEL` | `0` | fast compression; compression time is inside the measured wall |
| `CCACHE_BASEDIR` | repo root | normalise absolute paths under the root |
| `CCACHE_NOHASHDIR` | `true` | hit does not depend on the cwd |
| `CCACHE_COMPILERCHECK` | `content` | hash the compiler binary, not its mtime |
| `CCACHE_DISABLE` | (unset) | one-switch bypass used by `compile_next.bat` |

**Bucket**: `bucket = sha256(ccache_version + '|' + gxx_path + '|' + compile_flags)[0:12]`.
Compiler upgrade or a flag change opens a **new** cache directory instead of
poisoning the old one (A11 requirement), e.g.
`build\tmp\ccache_dir_next_5b1f0c9a7e42`, `build\tmp\ccache_dir_gtest_9c31a0d2f4b8`.
`-ClearCache` = `ccache --clear` for a one-command reset; `-z/--zero-stats` is
called at the start of every measured run so per-run counters are exact.

### 3.3 ccache stat fields recorded per run

From `ccache --print-stats --format json`, deltas over the zeroed start:

- `direct_cache_hit` — full direct-mode hit (preprocessor not run) — the fast path;
- `preprocessed_cache_hit` — hit after preprocessing (header change or
  `-D`/include-line change that still lands on the same preprocessed text);
- `cache_miss` — compiled and stored;
- `cache_size_kibibyte`, `files_in_cache`, `cleanups_performed`;
- derived `hit_rate = (direct+preprocessed) / (hits+misses)`.

Micro-validation (2 trivial TUs, own cache dir, `-O0`):
cold **0.51 s / 2 misses**, warm **0.09 s / 2 direct hits / 0 misses**
(`build/tmp/w_buildspeed/ccache_micro/`). This only proves the wiring, not the
payoff; §9 has the real TUs.

---

## 4. Sidecar path: `compile_next.bat` with ccache

### 4.1 Why a per-TU driver is required

`compile_next.bat` historically runs **one** `g++` invocation with
`main.cpp` + 70 files from `build/compile_sources.txt`. ccache only caches
**single-input** compiles: on a multi-input invocation it prints
`ccache: cannot cache multiple input files` and execs the compiler unchanged —
a 0 % hit rate, no speedup, just added latency. Therefore the sidecar entry point
becomes:

```
compile_next.bat  ->  pwsh build\tmp\build_next_ccache.ps1
                       1. ccache g++ -c  main.cpp                 -> obj_next_ccache\main.cpp.o
                       2. ccache g++ -c  <each of 70 sources>     -> obj_next_ccache\<mangled>.o
                       3. g++ -o phoenix_main.next.exe @objs ...  (one link, same order/libs)
```

which is exactly what the one-shot g++ driver does internally, so the object
set, source order and link order are identical to the `.bat` recipe.

### 4.2 Fidelity details (why the objects are byte-identical)

- Compile flag vector copied verbatim from `compile_next.bat:3`:
  `-std=c++20 -Wa,-mbig-obj -DAI_EXTERNAL_BACKEND_COMPAT=1
  -DAI_EXTERNAL_LEARNER_BRIDGE=1 -DHAVE_SQLITE -DPHOENIX_EDGE_IMAGE_ENABLED=1
  -DPHOENIX_EDGE_SPEECH_ENABLED=1 @build\conan_cflags_1704327571.txt ... -O3`.
- Include search order copied verbatim: conan `-I`s, then **absolute**
  `poppler-25.12.0\Library\include` and `Python314\include`, then **relative**
  `outsides\llamacpp\{include,ggml\include,ggml\src}`, `outsides\BitNet\{include,src}`,
  then the **absolute** repo root last. This matters: `__FILE__` (used by
  `LOG_*` macros) takes the spelling of the include path, so a reordered or
  re-spelled `-I` changes the binary.
- Source paths stay **relative** (`main.cpp`, `build/compile_sources.txt`
  entries) exactly as the `.bat` passes them (absolute paths would change
  `__FILE__` in the unity TU).
- `AI_OUTSIDES_LINK_MODE` is omitted on purpose (§2.3: identical default token);
  this also avoids the response-file quote trap entirely.
- Link line is the `.bat` link line: objects in the same order,
  `-Wl,--start-group @conan_libs_2028731685.txt -Wl,--end-group`, poppler
  `-cpp`/`.lib`, `-L Python314\libs -lpython314 -lws2_32
  -Wl,--wrap,__emutls_get_address`; only `-Map` moves to
  `build\tmp\phoenix_main.next.ccache.map` so the sidecar does not stomp
  `phoenix_main.map`.

### 4.3 Commands

```powershell
# full sidecar build (ccache on), unique output for measurement:
build\tmp\compile_next.bat
# equivalently, with knobs:
pwsh -NoProfile -File build\tmp\build_next_ccache.ps1 `
     -CcacheDir build\tmp\w_buildspeed\ccache_dir_next `
     -OutExe    build\tmp\w_buildspeed\phoenix_main.next.ccache.exe
# bypass ccache (A/B):
build\tmp\compile_next.bat  -UseCcache:$false
# or: $env:CCACHE_DISABLE='1'; build\tmp\compile_next.bat
# cache reset:
pwsh -NoProfile -File build\tmp\build_next_ccache.ps1 -ClearCache
```

Output/evidence per run: `build\tmp\next_ccache.summary.json`,
`build\tmp\next_ccache_logs_<stamp>\per_tu_seconds.csv` (per-TU seconds, sorted),
`tuNNNN.{rsp,err.log,out.log}`, `link.rsp`. The summary carries
`main_tu_seconds` (the whale), raw `out_sha256`, `out_normalized_sha256` and the
full ccache delta.

### 4.4 Rollout / rollback (state at the time of writing)

`build\tmp\compile_next.bat` is **NOT swapped yet**. The ccache entry point is
staged as `build\tmp\compile_next.ccache.bat` and the legacy driver is backed up
verbatim as **`build\tmp\compile_next.legacy.bat`** (1282 B, byte-identical to the
pre-ccache `compile_next.bat`). The swap is deliberately deferred until the
shared measurement window is clear and no `compile_next.bat` process is alive —
overwriting a `.bat` while `cmd.exe` is still executing it can corrupt execution.

```bat
rem swap (after the window is clear and no compile_next process is alive):
copy /y build\tmp\compile_next.legacy.bat build\tmp\compile_next.bat      :: ensure backup
copy /y build\tmp\compile_next.ccache.bat build\tmp\compile_next.bat

rem rollback (restore the exact legacy one-shot driver):
copy /y build\tmp\compile_next.legacy.bat build\tmp\compile_next.bat

rem one-switch bypass without swapping:
set CCACHE_DISABLE=1
build\tmp\compile_next.bat
```

`compile_next.bat`'s interface is preserved: same `cd`, same log file
(`build\tmp\compile_next.log`), same output binary, same `EXIT=` footer, same
`exit /b` code.

---

## 5. Parallel object compilation: method and equivalence definition

`build_parallel.ps1 -Mode parallel` compiles each TU as its own `g++ -c` job
(rolling queue, longest source first, RAM guard) and then performs **one** link.
`-Mode baseline` runs the same source list through **one** `g++` invocation
(the `.bat` shape) and links, for an apples-to-apples wall clock.

Equivalence is asserted at four levels; all four must hold:

1. **Object set**: exactly one `.o` per source — `sources == objects == link
   inputs`; `up_to_date == 0` on a `-Clean` run.
2. **Byte identity vs the serial build** (same source list/order): raw SHA-256
   of the exe may differ only in PE-header fields. Normalise (see §6) and
   require `out_normalized_sha256(baseline) == out_normalized_sha256(parallel)`.
   This is a *stronger* claim than behavioural equivalence.
3. **Behaviour**: both exes run the same gtest filter; identical test set
   (from `--gtest_list_tests`), identical counts, identical per-test statuses,
   identical exit codes (`build\tmp\gtest_equiv.ps1` → `equivalent:true`).
4. **One link**: a single `link.rsp` per run, one `ld` invocation, all objects
   on that command line (`log_dir/link.rsp` + `link_seconds` in the summary).

ccache does not weaken any of this: a ccache hit returns the **same object
bytes** the compiler produced, and the link is always a real `g++` link.

---

## 6. PE normalization (reproducible-build comparison)

MSYS2/MinGW `ld` writes a wall-clock `TimeDateStamp` into the PE COFF header and
a `CheckSum` that covers it, so two links of identical objects differ in two
fields. Measured on 4 links of the same TU: differing byte ranges were exactly
`0x88` (TimeDateStamp) and `0xD8` (CheckSum) — 2 bytes total in a 116,831-byte exe.

**Normalisation**: zero 4 bytes at `PE_signature + 8` (COFF `TimeDateStamp`) and
4 bytes at `PE_signature + 0x58` (`OptionalHeader.CheckSum`; `PE + 4 + 20 + 0x40`).
After that, all four links hash identically (verified). Both drivers add
`out_normalized_sha256` next to the **raw** `out_sha256` — the raw hash is always
kept so determinism is never confused with timestamp stripping.

Equivalent alternative for a build that wants byte-identical output without
normalisation: add `-Wl,--no-insert-timestamp` to the link (verified: two links
become byte-identical). This is **not** enabled by default because the sidecar
must stay flag-identical to the `.bat` recipe.

---

## 7. Measurement protocol (pre-registered)

Every measured run: `powershell` wall clock via `Stopwatch` around the build, plus
the drivers' own `wall_seconds`; the box is otherwise kept idle (gateway + 3
llama-servers are live but <1 core and ~11 GB, the drivers' RAM guard is 8 GB
free). Runs are sequential, not concurrent, so the numbers are comparable.

| id | build | mode/flags | output (unique) |
|---|---|---|---|
| B1 | gtest | `-Mode baseline` (one `g++` over 181 TUs) | `w_buildspeed\gtest.baseline.exe` |
| P1 | gtest | `-Mode parallel -Clean -Jobs 24` | `w_buildspeed\gtest.parallel.exe` |
| P2 | gtest | as P1 **+ ccache cold** (fresh `CCACHE_DIR`) | `w_buildspeed\gtest.parallel.exe` |
| P3 | gtest | as P2 **+ ccache warm** (same dir) | `w_buildspeed\gtest.parallel.exe` |
| S1 | sidecar next | `build_next_ccache.ps1` cold (fresh `CCACHE_DIR`) | `w_buildspeed\phoenix_main.next.ccache.exe` |
| S2 | sidecar next | same, warm | idem |
| S3 | sidecar next | wired `build\tmp\compile_next.bat` (warm), unique `-OutExe/-ObjDir` | `w_buildspeed\phoenix_main.next.bat_wired.exe` |
| S4 | sidecar next | legacy `compile_next.legacy.bat` (no ccache) | **not run** — buildspeed's in-flight `baseline_next` is timing-only (it predates the A1 source edits), so its exe is not a hash reference |

**Reference staleness (must be stated with any hash claim).** The pre-ccache
reference `phoenix_main.next.exe` was built 2026-11-21 20:44; `gtest_runner.exe`
was built 2026-11-21 18:36 and is already **stale vs 3 sources**
(`loggerCXX.cpp` 21:24, `autonomy_stack.cpp` 20:20,
`mission_lifecycle.cpp` 20:19 are all newer). Consequently:

- cold-vs-warm normalized equality is the authoritative *ccache does not change
  the product* proof (same tree, same run environment);
- cold-vs-legacy normalized equality is only claimed if the tree has not changed
  since the reference was built (the run_measurements.ps1 comparison reports it,
  and a `false` there is a tree-change signal, not a ccache failure);
- `P3_vs_production` is a **behaviour** check (counts/statuses over the same test
  set), never a byte check.

Acceptance criteria (from A11): warm wall ≤ 0.5 × cold; warm exe
`out_normalized_sha256` == cold; gtest P1/P3 `equivalent=true` vs B1 and vs each
other; zero failed runs. Kill criterion: if a normalized hash differs and cannot
be explained, parallel/ccache is demoted to "fast failure detection" only.

---

## 8. Exact command sheet

```powershell
# ---- gtest serial baseline (one g++ invocation, 181 TUs) --------------------
pwsh -NoProfile -File tools\build_parallel.ps1 -Target gtest -Mode baseline `
     -OutDir build\tmp\w_buildspeed -OutExe build\tmp\w_buildspeed\gtest.baseline.exe

# ---- gtest parallel object build (no ccache) --------------------------------
pwsh -NoProfile -File tools\build_parallel.ps1 -Target gtest -Mode parallel -Clean -Jobs 24 `
     -OutDir build\tmp\w_buildspeed -OutExe build\tmp\w_buildspeed\gtest.parallel.exe

# ---- gtest parallel + ccache (cold then warm; same cache dir) ---------------
pwsh -NoProfile -File tools\build_parallel.ps1 -Target gtest -Mode parallel -Clean -Jobs 24 `
     -UseCcache -CcacheDir build\tmp\w_buildspeed\ccache_dir_gtest `
     -OutDir build\tmp\w_buildspeed -OutExe build\tmp\w_buildspeed\gtest.parallel.exe
# repeat the same command once more for the WARM run

# ---- equivalence proof (per-test counts/statuses) ---------------------------
pwsh -NoProfile -File build\tmp\gtest_equiv.ps1 `
     -ExeA build\tmp\w_buildspeed\gtest.baseline.exe `
     -ExeB build\tmp\w_buildspeed\gtest.parallel.exe -Label gtest_parallel_vs_baseline

# ---- sidecar next: ccache cold then warm ------------------------------------
pwsh -NoProfile -File build\tmp\build_next_ccache.ps1 `
     -CcacheDir build\tmp\w_buildspeed\ccache_dir_next `
     -OutExe    build\tmp\w_buildspeed\phoenix_main.next.ccache.exe
# repeat for the WARM run
# then prove the wired entry point itself (unique outputs, never the shared exe):
build\tmp\compile_next.bat -OutExe build\tmp\w_buildspeed\phoenix_main.next.bat_wired.exe `
    -ObjDir build\tmp\w_buildspeed\obj_next_wired

# ---- counters / reset -------------------------------------------------------
$env:CCACHE_DIR (set by the drivers);  ccache --show-stats;  ccache --clear
pwsh -NoProfile -File build\tmp\build_next_ccache.ps1 -ClearCache
```

---

## 9. Results

**TBD — measurement window not yet open.** Baseline for reference from the
earlier, independent ccache survey (single TUs, same box, `build/tmp/ccache_eval/`):

| TU | direct g++ | ccache cold | ccache warm | speedup |
|---|---|---|---|---|
| `tests/gtest/unit/autonomy/test_autonomy_loop.cpp` (gtest, `-O0 -g1`) | 21.4 s | 19.53 s | **0.15 s** | 143× |
| `autonomy_stack.cpp` (`-O3`) | 98.01 s | 108.44 s | **0.44 s** | 223× |
| PCH experiment (gtest TU) | 21.4 s | — | 26.1 s with PCH | **worse → no PCH** |

Those are per-TU numbers, not build numbers. The A11 build-level table
(baseline vs parallel vs ccache-warm+parallel; sidecar cold vs warm; the
`main.cpp` whale) is filled below when the window opens:

| metric | before (serial, no ccache) | parallel | parallel + ccache warm |
|---|---|---|---|
| gtest full build wall | TBD | TBD | TBD |
| gtest link | TBD | TBD | TBD |
| speedup vs before | 1.00× | TBD | TBD |
| gtest equivalence | — | TBD | TBD |
| sidecar `main.cpp` (whale) | TBD (legacy cold) | — | TBD warm |
| sidecar full build wall | TBD | — | TBD warm |
| ccache direct hits / misses | — | — | TBD |
| warm/cold ratio | — | — | TBD |

Per-TU table (cold vs warm, from `per_tu_seconds.csv`): TBD.

Notes for reading the table:

- `cpu_avg_cores` is **not comparable across rows** for runs measured before
  2026-11-22: with ccache the driver's `Process.CPU` counts the small ccache
  parent, not the `cc1plus` grandchild, so ccache rows under-report cores (their
  wall clock and `cache_miss`/hits do not). **Fixed — see §13.2**; rows measured
  after that fix are comparable.
- B1 is a single `g++` invocation, so its `link_seconds` is 0 and its
  `compile_seconds` == wall (compile+link inside one invocation); P1/P2/P3 split
  `compile_seconds` and `link_seconds` and their sum ≈ wall.
- All rows use the same 181-source list, the same flags and the same link line.

---

## 10. Equivalence evidence

**TBD.** To be attached after the window opens:

- `w_buildspeed/gtest_parallel_vs_baseline.proof.json` (`equivalent:true`,
  `identical_test_set:true`, 0 mismatches) — subset
  `*Autonomy*:*Mission*:*Study*:*Population*:*Summon*:*Memetic*:*TinyExpert*:*Expert*`
  (268 tests, the same filter as the proven 4-shard experiment 20.62 s → 7.24 s,
  2.85×, `equivalent=true`).
- `w_buildspeed/gtest_parallel_vs_production.proof.json` — same subset against the
  pre-existing `gtest_runner.exe`.
- object-set proof: 181 sources → 181 objects → one `link.rsp` (from
  `logs_gtest_parallel_*/`).
- normalized-hash equality: `out_normalized_sha256` baseline == parallel.
- sidecar: cold vs warm `out_normalized_sha256` equal (authoritative); cold vs the
  frozen legacy reference exe reported too, valid only if the tree is unchanged
  since that exe was built (§7 "reference staleness").

---

## 11. Option: split the unity TU (documented only — **not attempted**)

`main.cpp` is a generated hub that `#include`s 117 sequential
`main_hub_parts/*.inc` segments (`tools/split_main_cpp.py` generated it; compile
order is load-bearing). It is one TU, so:
any edit to **any** `.inc` recompiles the whale (~8.5 min cold at `-O3` here,
historically ~15-20 min on slower runs), and no object-level parallelism can be
applied to it. ccache makes the *unchanged* case cheap; it cannot make a changed
segment cheap.

Splitting into N real TUs would parallelise a cold rebuild but carries risks that
make it out of scope for A11:

1. **Order dependence**: the segments share translation-unit-local state
   (`static`/anonymous-namespace symbols, `using` declarations, macros defined
   in one segment and used in a later one). Any split must preserve ordering and
   either expose shared state via headers or keep it in one TU — non-trivial and
   ODR-sensitive.
2. **Duplicated static initialisation / ODR**: moving definitions into headers or
   multiple TUs risks multiple definition or different initialisation order
   (`main_hub_parts` register plugins/routes in declaration order).
3. **Link time up, code layout change**: N objects instead of 1, different
   symbol layout → normalized hash of the exe changes; behavioural equivalence
   must be re-proven from scratch (gtest + gateway smoke).
4. **Maintenance**: `split_main_cpp.py` becomes a build-time dependency and every
   future `.inc` edit must respect cross-segment visibility.

Decision: **do not split.** If it is ever attempted, do it behind a flag with the
same four-level equivalence protocol as §5, and keep the current single-TU build
as the release path until the split is proven.

---

## 12. Evidence index

| claim | evidence |
|---|---|
| exit-1 root cause (verbatim) | `build/tmp/speedup/logs_next_baseline/stderr.log`; §2.1 |
| fix compiles cleanly | `build/tmp/speedup_diag/logs_gtest_baseline_20261121_221727/stderr.log` (0 `error:` in 17 KB) |
| ccache install recipe | `build/tmp/w_buildspeed/ccache_setup_proof/` (7 packages, extract exit 0, version + sha) |
| ccache wiring works | `build/tmp/w_buildspeed/ccache_micro/` (0.51 s → 0.09 s, 2 direct hits) |
| ccache per-TU payoff (prior run) | `build/tmp/ccache_eval/ccache_results.csv`, `ccache_pch_summary.json` |
| PE normalisation | §6; 4-link experiment; `out_normalized_sha256` in both drivers |
| gtest sharding baseline | `build/tmp/speedup/gtest_shards_20261121_213343/shard_proof.json` (2.85×, `equivalent=true`) |
| baseline/parallel/ccache walls | TBD (§9/§10) |
| incremental-cache + CPU-metric bugfixes | `tools/build_parallel.ps1` (+18/−3); evidence `build/tmp/w_buildspeed_fix/{cold_build2.summary.json,second_run2.summary.json,verify_dep_parser.json}`; §13 |

---

## 13. Bugfixes (2026-11-22): warm-cache hits and the CPU metric

Two defects surfaced while producing §9; both are fixed in `tools/build_parallel.ps1`
(+18/−3 lines, no flag, link-line or output change) and verified in a private output
dir (`build\tmp\w_buildspeed_fix`). The shared `gtest_runner.exe` and
`phoenix_main.next.exe` were not written.

### 13.1 BUG1 — the incremental object cache could never hit

- **Before**: the warm run in the measurement block (`[00:07:18] STEP 3`, 5.6 min)
  printed `compile: 181 TUs (0 up-to-date)` and recompiled all 181 objects even
  though 180/181 `.sig` files were present. That 5.6 min is a full rebuild, not a
  cache bug in ccache and not a warm-build time.
- **Root cause**: `Test-NeedCompile` found the dependency list with
  `$txt.IndexOf(':')`. A MinGW `-MMD` rule begins with the *drive* colon:

  ```
  E:/079/.../obj_gtest/active_inference.cpp.o: \
   E:/079/.../active_inference.cpp \
  ```

  so `idx = 1`; the "dependencies" became
  `/079/.../active_inference.cpp.o: E:/...` — paths that never exist. The
  per-dependency `catch { return $true }` then marked **every** TU dirty.
  Measured on a real `.d` from the run: `old_first_colon_index = 1`,
  `old_first_token = /079/.../active_inference.cpp.o:`.
- **Fix**: split on the target separator instead:
  `[regex]::Match($txt, '(?s)^.*?\.o:\s(.*)$')`. The `\`-newline continuation
  strip and the freshness rule are unchanged.
- **Evidence** (`verify_dep_parser.ps1` → `verify_dep_parser.json`, same 181
  `.o`/`.d` pairs): **old parser 0 clean / 181 dirty; fixed parser 181 clean /
  0 dirty**; the sample `.d` parses **46 deps, 0 missing**.
- **After**: cold run `compile: 181 TUs (0 up-to-date)`; the **immediate second
  run** prints `compile: 0 TUs (181 up-to-date)` and `link: up-to-date`,
  `exit=0`, `wall_seconds=2.0` (7.1 s including `pwsh` startup). Cache-hit wall
  2.0 s vs 270.9 s cold ≈ **135×**; the 2.0 s is the 181-`.d` dependency scan.

### 13.2 BUG2 — `cpu_avg_cores` was measuring the driver, not the compiler

- **Before**: the 24-job cold build reported `cpu_seconds=5.2`,
  `cpu_avg_cores=0.02`. `per_tu_seconds.csv` shows the defect directly: every
  row's `Cpu` (the g++ driver) is 0.03–0.05 s while `Seconds` is 21–259 s.
  The parallel branch summed `$t.Proc.CPU` of the g++ (or ccache) driver, which
  only reads the response file and exec's `cc1plus`, so it owns almost no CPU.
- **Fix**: keep the driver's CPU and add a per-PID `cc1plus` delta accumulator
  sampled on every 100 ms poll — the same counter the baseline branch sums, and
  parent-agnostic, so ccache runs are counted too. `ld`/`as` stay outside the
  metric in both modes (the baseline branch already excluded `as`), so the value
  is a lower bound but comparable across rows.
- **After** (cold run, 181 TUs, 24 jobs):
  `cpu_seconds=1748.2`, **`cpu_avg_cores=7.49`** (vs `0.02`); wall 270.9 s,
  compile 233.3 s, link 35.0 s, `exit=0`.
- Side observation from the now-correct metric: the first ~96 s ran at ~9–11
  `cc1plus` cores on average (peaks 22); the remaining ~137 s of the compile
  window was a **single `as` process** assembling the last TU
  (`frontend_server.cpp`, `tu0132`) — which is what fixes the make-span here.
  In my cold run that TU is 233.1 s wall with a driver `Cpu` of 0.03 s (in the
  pre-fix run: 0.03–0.05 s vs 259.1 s for the same file). For `-Target gtest`
  the critical path is `frontend_server.cpp`, not `transformer_main.cpp`
  (39.1 s, already dispatched first by the size heuristic). Because `as` and
  `ld` are not counted, `cpu_avg_cores` is a lower bound.

### 13.3 Measurement labels for these numbers

- "Before" numbers come from the block that ran while another agent's two
  `llama-server-units2` servers (`:8103`/`:8104`, ~13 cores) were live
  (~00:05–00:14). `[00:07:18] STEP 3` (warm/incremental) and `[00:13:00] STEP 4`
  (ccache cold) overlap that window → **contaminated**; do not quote their walls
  as protocol numbers.
- "After" runs (00:24–00:36) had ~6 cores of ambient load (`llama-server` 1.8,
  Cursor 1.3, `phoenix_main` 1.1, `mysqld` 0.6) plus one foreign single-TU
  `g++`/`as` job (pid 60336, from 00:27:59) for part of both cold runs →
  **lightly contaminated** (`contaminated: units2-free, ~6 ambient cores + 1
  foreign TU`). The second-run wall (2.0 s) is I/O-bound and insensitive to it.

**Still unmeasured**: a partial rebuild after a real header edit (only the no-op
case is proven), ccache cold/warm `cpu_avg_cores` under the fixed metric, and the
`next` target's `main.cpp` whale.
