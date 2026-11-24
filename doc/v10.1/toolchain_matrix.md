# Multi-toolchain portability matrix — compile / link / run evidence

Status: **read-only on the product.** No `compile.bat`, no `compile_gtest.bat`,
no service restart, no git commit, no change to `config/phoenix.json`. The only
production source change is a 13-line portability guard in
`emutls_once_compat.cpp` (approved category: "emutls shim portability"). All new
artifacts are sidecars under `build/tmp/toolchain_matrix/`.

Date: 2026-11-24. Scope: `E:\079\v6.0Alixander\phoenix` (Git working tree is left
dirty as it already was; nothing was committed).

## 0. Verdict

1. **The portable core runs green on four independent Windows toolchains.**
   The same 11-module gtest binary compiles, links and passes **11/11** under
   MinGW **g++ 16.1.0**, **Clang++ 23.1.5** (MinGW target), **clang-cl 23.1.5**
   (MSVC ABI) and **MSVC cl 19.44** (MSVC ABI). This is real execution, not just
   parsing.
2. **The whole application parses under two independent frontends.** Production
   `main.cpp` with the production include/define set passes `-fsyntax-only`
   under g++ (33.1 s) and clang++ (41.5 s).
3. **It also parses under a different architecture / libc / standard library.**
   aarch64 cross clang 15.0.4 + musl + libc++ fails on exactly one C++20 feature
   (`std::atomic<std::shared_ptr>`) and passes `-fsyntax-only` on the whole of
   `main.cpp` once the 4-line `atomic_load/atomic_store` fix is pre-included.
4. **aarch64 and ARMv7 cross compile + link succeed** for the full 11-module
   subset (real ELF binaries). They cannot be executed here: WSL is disabled and
   there is no qemu-user on this Windows host.
5. **One blocker was fixed in production:** MSVC could not parse the GNU asm
   labels in `emutls_once_compat.cpp`. The shim is now compiled only for GNU
   toolchains and becomes an empty TU elsewhere. Re-verified: MSVC per-TU probe
   went 9/10 -> 10/10; MinGW g++ still compiles it.
6. **One blocker is verified fixable but not applied:** libc++ 15 lacks
   `std::atomic<std::shared_ptr>`. Replacing it with `std::atomic_load` /
   `std::atomic_store` in `phoenix_config.hpp` is mechanically small; a patched
   copy compiles+links on aarch64 and unlocks the whole-app aarch64 parse.
7. **A latent defect was discovered:** `blockSparseMatMul(..., threshold=0)`
   skips **no** block because the test is `fabs(A) >= threshold`, contradicting
   the header's "only true zeros skipped, exact" contract. One-character fix
   proposed, not applied (behavioural change, outside the portability scope).
8. **MSVC whole-app link remains blocked by the dependency set, not by the
   sources:** the Conan artifacts (drogon/trantor/opencv/...) are GCC-ABI, and
   the MinGW link line uses `-Wl,--wrap`. That is an environment/rebuild
   problem, code-fixable but not cheap.

## 1. Requirement interpretation and method

"High availability" here means: **the software must still run — or at minimum
compile and link — under any configuration.** A single compiler cannot prove
that; a matrix of independent frontends, ABIs, standard libraries and target
architectures can.

Two proof tiers were used, exactly as requested:

* **Tier A — whole app, frontend only.** `-fsyntax-only` on `main.cpp` with the
  production include/define flags (plus `/c` per-TU probes for the MSVC ABI,
  which cannot consume the GNU link line).
* **Tier B — portable subset, full build.** Compile **and link** a small gtest
  binary, then **run** it. Every toolchain rebuilds `gtest-all.cc` and SQLite
  with its own compiler, so no GCC/MSVC ABI mixing is hidden.

The subset is the requested 11 modules plus three transitive link dependencies
of `mission_lifecycle`:

| Module | Kind | Test in the harness |
|---|---|---|
| `matrix_respawn_policy.hpp` | header-only | backoff / window / cap / injected clock |
| `mission_lifecycle.{hpp,cpp}` | .cpp | assign, pressure, replicate, child-done, complete, JSON round-trip |
| `sparse_block_matmul.{hpp,cpp}` | .cpp | dense vs sparse equality, block skip, Frobenius bound |
| `graph_diffusion_summarizer.{hpp,cpp}` | .cpp | ranking, text summary, JSON overload |
| `emotion_system.{hpp,cpp}` | .cpp + SQLite | tensor math, appraisal, persistence round-trip |
| `phoenix_config.hpp` | header-only | dot-path get/getOr, fallbacks, loaded flag |
| `json_safe.hpp` | header-only | missing / null / wrong type / non-object |
| `active_inference.{hpp,cpp}` | .cpp | EFE plan, predict, observe, TD(0), serialization |
| `context_window_pack.hpp` | header-only | summary pinning, token estimate, slot budget |
| `hint_cache.hpp` | header-only | hit, TTL expiry, LRU bound, session invalidation |
| `memetic_frame.{hpp,cpp}` | .cpp | fuse, canonical id, query rows, graph seeds, registry |
| `subconscious_profile.cpp` | support | required by `MissionGenome::toJson/fromJson` |
| `primal_sensation.cpp` | support | required by `SubconsciousProfile` |
| `instinct.cpp` | support | required by `SubconsciousProfile` |

Harness: `build/tmp/toolchain_matrix/harness/toolchain_smoke_test.cpp`
(one gtest suite per module, 11 suites). `gtest` 1.14.0 and SQLite 3.54.1
amalgamation are rebuilt per toolchain.

## 2. Inventory (before installing anything)

| Component | Version | Location / detection | State |
|---|---|---|---|
| MSVC cl | 19.44.35229.0, toolset `14.44.35207` | `...\BuildTools\VC\Tools\MSVC\14.44.35207\bin\Hostx64\x64\cl.exe` | present |
| vcvars64 | — | `...\BuildTools\VC\Auxiliary\Build\vcvars64.bat` | present |
| MinGW g++ / gcc | 16.1.0 (MSYS2 Rev5) | `C:\msys64\mingw64\bin`, target `x86_64-w64-mingw32` | present, baseline |
| Clang / clang++ | — | not on PATH; no `C:\Program Files\LLVM` | **missing** |
| clang-cl | — | not on PATH | **missing** |
| lld | — | not installed | **missing** |
| WSL | feature disabled | `Microsoft-Windows-Subsystem-Linux=Disabled`, `VirtualMachinePlatform=Disabled`, no `HKCU\...\Lxss` distros; `wsl -l -v` prints installer help, exit 1 | **unavailable** |
| CMake | 4.4.4 | `D:\cloudworkfile\tools\python311\Scripts\cmake.exe` | present |
| Ninja | 1.13.2 (kitware.jobserver) | `...\python311\Scripts\ninja.exe` | present |
| GNU make | `mingw32-make` 4.4.1 | `C:\msys64\mingw64\bin\mingw32-make.exe` (plain `make` not installed) | present |
| Python | 3.14.6 | `C:\msys64\mingw64\bin\python.exe` | present |
| Conan | 2.33.0 | `...\python311\Scripts\conan.exe` | present |
| Conan profile | gcc 16, x86_64, libstdc++11, gnu17, Release, Windows | `CONAN_HOME=build\conan_home` | present |
| gtest | 1.14.0 | `build\conan_home\p\b\gtest85ec487a18d6b\p` | present |
| aarch64 / ARMv7 cross | clang 15.0.4 + musl + libc++ 15 | DevEco Studio OpenHarmony SDK (`native\llvm\bin\clang++.exe`, `native\sysroot`) | present (found; not installed by this round) |
| RISC-V cross | — | SDK sysroot has `asm-riscv` but no `bits/alltypes.h` for riscv64 | not cheap |
| Other compilers | TCC / ICC / ARMCC | none on PATH | not evaluated |

WSL deserves the explicit finding: `wsl.exe` exists but the optional feature is
**Disabled** and no distribution is registered. Enabling it requires an
administrator change plus a reboot, which the task forbids ("do NOT install
anything that requires a reboot"). Therefore the requested WSL g++/clang and
`g++-aarch64-linux-gnu` path was **not** taken.

## 3. Installs performed (approved; no reboot)

```powershell
& 'C:\msys64\usr\bin\pacman.exe' -Sy --noconfirm
& 'C:\msys64\usr\bin\pacman.exe' -S --noconfirm --needed `
    mingw-w64-x86_64-clang mingw-w64-x86_64-lld
```

Resolved: `mingw-w64-x86_64-clang 23.1.5-1`, `clang-libs 23.1.5-1`,
`llvm-libs 23.1.5-1`, `lld 23.1.5-1`, `libxml2 2.15.4-3` — 88.12 MiB download,
604.96 MiB installed, into the **existing** `C:\msys64\mingw64` prefix. That is
the preferred "clang++ MinGW target, zero ABI work" route: it uses the existing
MinGW libstdc++/CRT, so the g++-built headers and runtimes remain valid.

SQLite 3.54.1 amalgamation was downloaded because the Conan `sqlite3` is
GCC-built and therefore cannot be consumed by MSVC, clang-cl or the aarch64
cross link:

```powershell
Invoke-WebRequest 'https://www.sqlite.org/2026/sqlite-amalgamation-3540100.zip' ...
Expand-Archive ... build\tmp\toolchain_matrix\downloads\sqlite
```

A Zig cross toolchain download was started as a fallback but the transfer on
this link was ~17 KB/s (18 MB in ~18 min). It was abandoned and deleted once the
already-installed OHOS aarch64/ARMv7 toolchain was found; no partial download
remains.

## 4. The matrix

Tier A = whole-app frontend probe. Tier B = subset compile + link + run.

| # | Toolchain | Tier A: `main.cpp` / TUs | Tier B: build + link | Tier B: run | Status | Blockers |
|---|---|---|---|---|---|---|
| 1 | MinGW **g++ 16.1.0** (x86_64-w64-mingw32) | **PASS** 33.1 s | PASS | **PASS 11/11** | GREEN | none |
| 2 | **Clang++ 23.1.5** (x86_64-w64-windows-gnu) | **PASS** 41.5 s | PASS | **PASS 11/11** | GREEN | deprecation warnings only |
| 3 | **clang-cl 23.1.5** (MSVC ABI) | TUs **PASS 10/10**; `main.cpp` not attempted | PASS | **PASS 11/11** | GREEN subset / AMBER whole app | pre-guard emutls `LNK2019` (the shim is now an empty TU on MSVC ABI); Conan libs are GCC-ABI |
| 4 | **MSVC cl 19.44** (MSVC ABI) | TUs **10/10 after fix** (9/10 before); `main.cpp` not attempted | PASS | **PASS 11/11** | GREEN subset / AMBER whole app | `emutls` GNU asm (`C2146`) fixed by the guard; GCC-ABI Conan libs + `--wrap` remain |
| 5 | **clang 15.0.4 aarch64-linux-ohos** (musl, libc++ 15) | **PASS with config fix** (76.9 s); without fix 2 errors | PASS (all 11) | **NOT RUN** | AMBER | libc++ 15 lacks `std::atomic<std::shared_ptr>`; no aarch64 execution environment |
| 6 | **clang 15.0.4 armv7-linux-ohos** (musl, libc++ 15) | not probed | PASS (all 11) | **NOT RUN** | AMBER | same header; no emulator |
| 7 | WSL g++ / clang (requested) | — | — | — | N/A | WSL + VM Platform disabled, no distro; enabling needs reboot |
| 8 | riscv64 cross | — | — | — | N/A | sysroot has no riscv64 `bits/alltypes.h`; not cheap |
| 9 | **MSVC cl + nvcc, CUDA llama-server** (baseline) | n/a | n/a | already verified before this round | GREEN baseline | none |

Tier-B artefact sizes / formats:

| Toolchain | Binary | Size | Format |
|---|---|---|---|
| g++ 16.1.0 | `run/gcc/subset_gcc.exe` | 6,440,731 B | PE32+ x86-64 (static libgcc/libstdc++) |
| clang++ 23.1.5 | `run/clang/subset_clang.exe` | 6,674,540 B | PE32+ x86-64 (static) |
| MSVC cl | `run/msvc/subset_msvc.exe` | 1,954,304 B | PE32+ x86-64, MSVC runtime |
| clang-cl | `run/clangcl/subset_clangcl.exe` | 2,521,600 B | PE32+ x86-64, MSVC runtime |
| aarch64 cross | `bin/aarch64/subset_aarch64` | 2,500,440 B | ELF64 little-aarch64, `EM_AARCH64 (0xB7)` |
| ARMv7 cross | `bin/armv7/subset_armv7` | 2,630,628 B | ELF32 little-arm, `EM_ARM (0x28)` |

The cross binaries were checked with `llvm-readobj --file-headers`, so they are
genuine target artifacts rather than renamed host PE files.

## 5. Tier A detail

### 5.1 Production flags used

The exact production flags from `compile.bat` were reproduced (without any link
step): `-std=c++20 -include cstdint`, `-DAI_EXTERNAL_BACKEND_COMPAT=1`,
`-DAI_EXTERNAL_LEARNER_BRIDGE=1`, `-DHAVE_SQLITE`,
`-DPHOENIX_EDGE_IMAGE_ENABLED=1`, `-DPHOENIX_EDGE_SPEECH_ENABLED=1`,
`-DAI_OUTSIDES_LINK_MODE="headers-only"`, the Conan includes generated by
`pkg-config --with-path=build`, plus poppler, Python 3.14, llama.cpp and BitNet
includes. Full command in `build/tmp/toolchain_matrix/commands.md`.

| Probe | Result | Wall time | Notes |
|---|---|---|---|
| g++ 16.1.0 `main.cpp` | exit 0 | 33.1 s | no errors |
| clang++ 23.1.5 `main.cpp` | exit 0 | 41.5 s | 8 warnings (old nlohmann literal operators, `/*` in comments) |
| aarch64 clang 15.0.4 `main.cpp` | exit 1 -> exit 0 | 61.4 s -> 76.9 s | 2 errors in `phoenix_config.hpp`; pass with the 4-line fix pre-included |

The 33-42 s figures are wall-clock on this host and are consistent with the
previously reported ~30.6 s probe; they are not a benchmark.

`-fsyntax-only` proves headers, templates and declarations parse for the target.
It does **not** prove code generation or linking, which is why Tier B exists.

### 5.2 MSVC-ABI per-TU probe

Because the production link line is GNU-specific (`-Wl,--wrap`,
`-Wa,-mbig-obj`, `--start-group`), the MSVC-ABI proof is per translation unit
with the requested flags:

```bat
cl /nologo /c /std:c++20 /EHsc /O2 /MD /bigobj /D_CRT_SECURE_NO_WARNINGS
   /I<root> /I<json> /I<sqlite> <TU>.cpp /Fo<obj>
```

| TU | MSVC before guard | MSVC after guard | clang-cl |
|---|---|---|---|
| mission_lifecycle | PASS | PASS | PASS |
| sparse_block_matmul | PASS | PASS | PASS |
| graph_diffusion_summarizer | PASS | PASS | PASS |
| emotion_system | PASS | PASS | PASS |
| active_inference | PASS | PASS | PASS |
| memetic_frame | PASS | PASS | PASS |
| subconscious_profile | PASS | PASS | PASS |
| primal_sensation | PASS | PASS | PASS |
| instinct | PASS | PASS | PASS |
| emutls_once_compat | **FAIL** | **PASS** | PASS (empty TU after guard; pre-guard link failed) |

## 6. Exact blocker errors

### 6.1 MSVC cannot parse GNU asm labels (`emutls_once_compat.cpp`)

Before the guard (`cl /c ...`):

```text
emutls_once_compat.cpp(27): error C2146: 语法错误: 缺少";"(在标识符"__asm__"的前面)
emutls_once_compat.cpp(27): error C4430: 缺少类型说明符 - 假定为 int
emutls_once_compat.cpp(26): error C2440: "初始化": 无法从"const char [29]"转换为"int"
emutls_once_compat.cpp(26): error C2059: 语法错误:"="
emutls_once_compat.cpp(26): error C2143: 语法错误: 缺少";"(在"{"的前面)
```

i.e. **C2146** missing `;` before `__asm__`, **C4430** missing type specifier,
**C2440**, **C2059**, **C2143**, **C2447** (missing function header) on the two
`__asm__("__emutls_v....")` declarations. GNU asm labels are not part of the
MSVC grammar.

### 6.2 clang-cl compiled the shim but could not link it (pre-guard evidence)

This section records the state **before the guard** (the object was kept and
linked on its own to characterise the blocker). `clang-cl` accepts the GNU asm
label syntax, but the MSVC STL has no `std::__get_once_call`, and
`__real___emutls_get_address` only exists with GNU ld's `--wrap`:

```text
error LNK2019: 无法解析的外部符号 "void (__cdecl*& __cdecl std::__get_once_call(void))(void)"
                (?__get_once_call@std@@YAAEAP6AXXZXZ)，函数 __wrap___emutls_get_address 中引用了该符号
error LNK2019: 无法解析的外部符号 "void * & __cdecl std::__get_once_callable(void)"
                (?__get_once_callable@std@@YAAEAPEAXXZ)，函数 __wrap___emutls_get_address 中引用了该符号
error LNK2019: 无法解析的外部符号 __real___emutls_get_address，函数 __wrap___emutls_get_address 中引用了该符号
error LNK1120: 4 个无法解析的外部命令
```

(The fourth unresolved symbol was `main`, because the probe linked this single
TU on its own; it is an artefact of the probe, not a finding. **After the
guard** this TU is empty for clang-cl/MSVC, so none of these symbols are
generated; the only remaining MSVC-ABI whole-app requirement is to omit
`-Wl,--wrap` from the link line.)

### 6.3 libc++ 15 has no C++20 `std::atomic<std::shared_ptr>`

aarch64 / ARMv7 cross compile of `phoenix_config.hpp` (and of `main.cpp`):

```text
.../libcxx-ohos/include/c++/v1/atomic:911:37: error: _Atomic cannot be applied to
  type 'std::shared_ptr<const nlohmann::basic_json<>>' which is not trivially copyable
.../libcxx-ohos/include/c++/v1/atomic:1422:5: error: static assertion failed due to
  requirement 'is_trivially_copyable<std::shared_ptr<...>>::value':
  std::atomic<T> requires that 'T' be a trivially copyable type
```

The GCC/libstdc++ and MSVC STLs implement the C++20 `atomic<shared_ptr>`
specialization; libc++ 15 (the OHOS SDK) does not.

### 6.4 No WSL, no emulator

```text
Microsoft-Windows-Subsystem-Linux : Disabled
VirtualMachinePlatform            : Disabled
HKCU\Software\Microsoft\Windows\CurrentVersion\Lxss : (empty)
wsl -l -v : prints the installer help, exit code 1
```

There is no `qemu-aarch64.exe`/`qemu-arm.exe` user-mode emulator on this host;
the MSYS2 QEMU packages target an ARM64 host or system emulation. The
DevEco/OHOS SDK ships no aarch64 runner for a Windows x86_64 host. Cross
binaries therefore stop at **link**, not **run**.

## 7. Minimal portable fixes

| Cell | Minimal change | Code-fixable? | Applied? |
|---|---|---|---|
| MSVC parse of `emutls_once_compat.cpp` | compile the shim only for `__GNUC__ && !_MSC_VER`; empty TU otherwise | yes | **YES** (13 lines) |
| clang-cl/MSVC link of the shim | the guard makes the TU empty on MSVC ABI, so no shim symbols are generated; a whole-app MSVC-ABI link must still omit `-Wl,--wrap,__emutls_get_address` | yes, build-flag only | guard applied |
| libc++ 15 `atomic<shared_ptr>` | replace with `std::atomic_load(&snap_)` / `std::atomic_store(&snap_, ...)` (4 lines), or plain `shared_ptr` + mutex | yes | **NO** — proposed and verified by pre-include |
| MSVC whole-app | rebuild the Conan dependency set with an MSVC profile (drogon/trantor/opencv/...), then `-Wa,-mbig-obj` -> `/bigobj`, `-include cstdint` -> `/FIcstdint`, remove `--wrap`/`--start-group` | yes, but environmental and large | no |
| aarch64/ARMv7 run | enable WSL2 + install `qemu-user`, or run on real hardware | not code | no (reboot constraint) |
| `sparse_block_matmul` threshold 0 | `fabs(A) >= threshold` -> `>` so the documented "exact zeros skipped" holds | yes, 1 character | no (behavioural, outside scope) |

### 7.1 Applied: emutls portability guard

`emutls_once_compat.cpp` now wraps its implementation:

```cpp
#include <cstddef>
#include <cstdint>

/* Toolchain portability gate. ... MSVC / clang-cl (MSVC ABI): there is no GNU
   emulated-TLS runtime and no std::__get_once_call/... in the MSVC STL ... */
#if defined(__GNUC__) && !defined(_MSC_VER)
   ... existing shim ...
#endif  /* defined(__GNUC__) && !defined(_MSC_VER) */
```

`#if defined(__GNUC__) && !defined(_MSC_VER)` keeps the shim on MinGW g++ and
MinGW clang++ (both GNU ABI/libstdc++) and removes it from MSVC and clang-cl.
Verified: g++ still compiles the TU (exit 0), MSVC probe 10/10, clang-cl 10/10.

### 7.2 Verified proposal: `phoenix_config.hpp` atomic

Patched copy: `build/tmp/toolchain_matrix/shadow_root/phoenix_config.hpp`
(production file untouched). Changes:

```cpp
// readers
const auto snap = std::atomic_load(&snap_);            // was snap_.load()
return *std::atomic_load(&snap_);                      // was *snap_.load()
// writer
std::atomic_store(&snap_, std::make_shared<const nlohmann::json>(std::move(merged)));
// member
std::shared_ptr<const nlohmann::json> snap_{...};      // was std::atomic<std::shared_ptr<...>>
```

Evidence: the patched header compiles+links for aarch64
(`bin/aarch64/config_fix_check`, 54,688 B), and `main.cpp -fsyntax-only` for
aarch64 exits 0 when the patched header is pre-included. This is a **4-line
mechanical change**; it was not applied because it touches a hot-path
concurrency primitive and the task's approved change list named the emutls shim
and compile flags only.

### 7.3 Flags translation for an MSVC-ABI build

| MinGW flag used by `compile.bat` | MSVC / clang-cl equivalent |
|---|---|
| `-std=c++20` | `/std:c++20` |
| `-Wa,-mbig-obj` | `/bigobj` |
| `-include cstdint` | `/FIcstdint` |
| `-O3` | `/O2` (or `/Ox`) |
| `-DHAVE_SQLITE` / `-D...` | `/DHAVE_SQLITE` / `/D...` |
| `-I<dir>` | `/I<dir>` |
| `-Wl,--start-group ... -Wl,--end-group` | no direct equivalent; order libraries and use `/WHOLEARCHIVE:` only where needed |
| `-Wl,--wrap,__emutls_get_address` | none (MSVC ABI has no emulated TLS) |
| `-pthread` | none (use `std::thread`) |
| `-static-libgcc -static-libstdc++` | `/MT` (or `/MD` with redistributables) |

### 7.4 Latent defect found by the harness

`sparse_block_matmul.cpp:36` uses:

```cpp
if (std::fabs(A[i * K + k]) >= threshold) { skip = false; break; }
```

With `threshold == 0.0f`, `fabs(...) >= 0` is true even for exact zeros, so **no
block is ever skipped** and `blockSparseMatMul(..., 0.0f)` returns 0 skipped
blocks. The header comment promises "threshold = 0 (only true zeros skipped) is
EXACT", which implies the zero block should be skipped without changing the
result. Changing `>=` to `>` makes threshold 0 skip exact-zero blocks as
documented; it is a one-character behavioural fix and was left out of this
round. The harness was adjusted to assert the current behaviour (exactness at
0, skip at 0.1) and to zero-initialise `C` because skipped rows are documented
as "remain zero" (the function does not write them).

## 8. What the matrix proves — and what it does not

**Proves:**

* The 11-module core is not MinGW-specific: it builds, links and runs under two
  different GCC-ABI compilers and two different MSVC-ABI compilers.
* The whole app's headers/templates parse under GCC 16, Clang 23, and Clang 15
  targeting aarch64/musl/libc++ (after one small, verified fix).
* The same core compiles and links to genuine aarch64 and ARMv7 ELF binaries.
* Every failure is attributable to a concrete, small, code-fixable cause or to
  the missing execution environment — none is an unexplained source-level
  portability failure.

**Does not prove:**

* Execution on aarch64/ARMv7 (no WSL/qemu-user; cross stops at link).
* Whole-app **link** under clang++/MSVC; only `-fsyntax-only` (clang++) and
  per-TU `/c` (MSVC ABI) were in scope, because the Conan dependency binaries
  are GCC-ABI and the production link line is GNU-only.
* That all 300+ production TUs are portable — the subset is the requested
  dependency-light slice; `main.cpp` add its header transitively, which is why
  Tier A is run on it.

**Suggested release gate (cheap, ~2 min):**

1. production `compile.bat` (unchanged) — MinGW baseline;
2. `clang++ -fsyntax-only main.cpp` with the production flags — catches
   frontend regressions;
3. build+run the 11-module subset with MSVC or clang-cl — catches MSVC-ABI
   breakage early;
4. aarch64 cross compile+link of the subset — catches libc++/musl and 64-bit
   ARM assumptions.

## 9. Evidence index

All paths relative to `phoenix/`:

* Harness: `build/tmp/toolchain_matrix/harness/toolchain_smoke_test.cpp`
* Scripts: `build/tmp/toolchain_matrix/scripts/{build_mingw_subset.ps1,
  build_msvc_subset.bat, build_cross_subset.ps1, probe_tus.bat, msvc_probe.bat}`
* Commands: `build/tmp/toolchain_matrix/commands.md`
* Machine summary: `build/tmp/toolchain_matrix/results.json`
* Tier-A logs: `build/tmp/toolchain_matrix/logs/tierA_{gcc,clang,msvc,clangcl,aarch64}/`
  (pre-guard reproductions: `tierA_msvc/emutls_pre_guard.log`,
  `tierA_clangcl/emutls_pre_guard_{compile,link}.log`; source snapshot
  `probes/emutls_pre_guard.cpp`)
* Tier-B logs: `build/tmp/toolchain_matrix/logs/{gcc,clang,msvc,clangcl,aarch64,armv7}/`
* Runners: `build/tmp/toolchain_matrix/run/{gcc,clang,msvc,clangcl}/subset_*.exe`
* Cross binaries: `build/tmp/toolchain_matrix/bin/{aarch64,armv7}/subset_*`
* Proposed config patch + check:
  `build/tmp/toolchain_matrix/shadow_root/{phoenix_config.hpp,config_portability_check.cpp}`
  and `build/tmp/toolchain_matrix/bin/aarch64/config_fix_check`
* Downloads: `build/tmp/toolchain_matrix/downloads/sqlite/...` (SQLite 3.54.1)
* Production change: `emutls_once_compat.cpp` (+13 lines, guard only)
* This document: `doc/v10.1/toolchain_matrix.md`

## 10. Reproduction

See `build/tmp/toolchain_matrix/commands.md`. The matrix is reproducible with
four scripts and needs no network once the SQLite amalgamation is present.
