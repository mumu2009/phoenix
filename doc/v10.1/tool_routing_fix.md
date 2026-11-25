# Tool-routing fix — a written answer must never be replaced by the latent niche index

Status: **FIXED in the working tree, verified header-level + by an isolated
sidecar ROWS re-run.** 2026-11-25, Asia/Shanghai. Contains **no git commit**,
**no production restart** and **no `compile.bat`**; the isolated CPU backend and
gateway were stopped at the end of the run.

Follows the differential instrument defect recorded in
`doc/v10.1/rows_ab_relevance.md` §14.5 (and §12 09:44): the model answered
4/4 facts and then appended a ```` ```python ```` block; the shipped latent
tool resolver fired `[index-tool] niche=math` and **replaced the whole reply**,
so `deliverable.md` was 0 bytes in **7/24** ROWS mission-runs and **0/24** in
PROMPT/BOTH.

---

## 1. The defect, in the shipped call path

All of this is one function-local lambda, `resolveToolIntent`, inside the
mission deliberator (`main_hub_parts/111_class_gatewayserver.inc`, ~L3144):

1. `[chat] llamacpp(split) ok=1 replyLen=210` — the model wrote a complete answer
   (`STATUS:` line, `## Findings`, the four values) and then a fenced Python tail.
2. Exact tool-name pass: skipped when `looksLikeDocument` is true. That guard is
   `text.size() > 180 || starts with **/# || "chapter " || "\n**" || "\n#"` —
   a **document-shape** test, not an "is this already an answer" test.
3. Niche index: `if (toolName.empty()) { inferLatentTool(text) }` — **ungated**;
   `looksLikeDocument` did not apply to this branch.
4. `inferLatentTool` (`memetic_existence.hpp`) tokenises the *whole* reply into
   one stream. A fenced block is not distinguished from prose, so a code line
   such as `memo = "VX4471"` / `values = {'code': ...}` normalises to
   `number operator number` and opens the `math-expr` niche
   (`lift=6e+06 order=0.333 hits=2` in the frozen logs). `hasArithmeticExpr`
   only keeps an incidental `=` in prose from opening it; it does not know about
   code blocks.
5. On a hit the tool executes and the resolver returns `std::string()`
   (both the pre-existing-JSON catch branch ~L3745 and the non-JSON branch
   ~L3804). The reply therefore never reaches
   `applyMarkdownFenceProtocol(...)` / the deliverable write. The tool result
   goes to `tool-last-result.md`; the answer is gone.

Two secondary facts made the defect un-fixable from config in the frozen image:

- `mission.plainTextOnly=true` would stop the parsing but inject "no markdown
  headings" into the prompt, breaking the frozen `STATUS:`/`## Findings`
  format contract — so it was not a usable lever.
- There was **no switch** for the niche index at all.

Why it was differential to ROWS in the A/B: the rows-only payload made the 8B
append a Python block after the answer; PROMPT/BOTH replies did not produce the
fence (`rows_ab_relevance.md` §14.5). Content was always there: the pre-registered
reply-level rescue measured **96/96** on the same runs.

---

## 2. Fix

Three layers. All are safe defaults: the shipped gateway behaviour loses no
written answer, and the explicit tool-name path is untouched.

### 2.1 Answer / intent boundary (header, testable)

New helpers in `phoenix::memetic` (`memetic_existence.hpp`, after
`hasArithmeticExpr`):

- `textOutsideCodeFences(text)` — lines outside ```` ``` ```` fences; an
  **unclosed** fence is code to the end (an unterminated block is not prose).
- `hasFencedCodeBlock(text)`.
- `alnumCharsOutsideCodeFences(text)`.
- `kSubstantiveAnswerMinAlnum = 24` — a one-line command is below it, a written
  answer far above it.
- `hasSubstantiveAnswerBody(text)` — prose outside fences has >= 24 alnum chars.
- `codeFenceTailAfterAnswer(text)` — **the defect shape**: a fence exists *and*
  the prose outside it is a substantive answer.
- `replyIsPrimarilyCodeBlock(text)` — a fence exists and there is no substantive
  prose (the legitimate code-only case).

`inferLatentTool` now returns no tool for `codeFenceTailAfterAnswer(text)`, so
the niche can never open on a fence tail even if called directly:

```cpp
inline LatentTool inferLatentTool(const std::string &text) {
  LatentTool none;
  if (text.size() < 8 || text.size() > 600)
    return none;
  /* An answer with a code-fence tail is an answer. ... */
  if (codeFenceTailAfterAnswer(text))
    return none;
  ...
```

### 2.2 Gateway guard and explicit switch

In `111_class_gatewayserver.inc`:

```cpp
const bool nicheToolRouting =
    phoenix::cfgOr<bool>("mission.nicheToolRouting", false);   // DEFAULT SAFE = OFF
...
const bool answerWithCodeTail =
    phoenix::memetic::codeFenceTailAfterAnswer(text);
if (answerWithCodeTail && config_.httpLog)
  std::cout << "[index-tool] skip answer-with-code-tail len=" << text.size()
            << " proseAlnum="
            << phoenix::memetic::alnumCharsOutsideCodeFences(text) << std::endl;
...
if (!looksLikeDocument && !answerWithCodeTail) { /* exact tool-name pass */ }
...
if (toolName.empty() && nicheToolRouting &&
    !looksLikeDocument && !answerWithCodeTail) { /* niche index */ }
```

So: the niche index is now (a) **off by default**, (b) gated behind the
document-shape check, and (c) never run on an answer + fence tail. The
answer+fence guard also protects the exact tool-name pass, since a fence tail
must not cause replacement by any route. A pure code-only reply has no
substantive prose, so it still routes (e.g. a fenced `2 * 3` block → `math`).

`mission.nicheToolRouting=false` is also written into the shipped
`config/phoenix.json` mission block (discoverable default). Research profiles
that do not carry the key inherit the same `false` fallback; to re-enable the
niche index in a profile set `"mission": { "nicheToolRouting": true }`.

Full diff: `build/tmp/tool_routing_fix_20261125/fix.diff` (3 tracked files,
+166/−3). `config/phoenix.json` is gitignored; its one-line addition is the
`nicheToolRouting` key above.

---

## 3. Golden tests

All header-level; **no `compile.bat`**, no production binary touched.

| suite | artifact | result |
|---|---|---|
| existing 25-check golden probe (`rows_readability_20261125/probe_parse.cpp`, rebuilt against the patched headers) | `build/tmp/tool_routing_fix_20261125/probe_parse.exe` | **25/25** (`SUMMARY pass=25 fail=0`) |
| new golden probe for this defect | `probe_tool_routing.exe` | **17/17** |
| memetic gtest suite, standalone (gtest from `build/conan_home`) | `memetic_gtest.exe` | **28/28** (25 pre-existing + 3 new) |

The new probe covers the required cases:

- **(a) answer + ```` ```python ```` tail stays intact** — the exact 4/4-facts
  shape is not a tool intent; the prose body keeps `VX4471`, `Cinder9`, `N7Q`,
  `0620`; the fence content does not leak into the prose body.
- **(b) pure code-only reply still routes** — fenced `total = 2 * 3` → `math`;
  bare `2 + 2 = 4` → `math`; unfenced `print(2 * 3)` → `math`; short command +
  fence → `math`.
- **(c) `1.` lists are still prose** — numbered answers with and without a code
  tail → no tool; genuine numbered arithmetic (`1. 2 + 2 = 4`) → `math`.
- **unclosed fence** — code after an unterminated ```` ``` ```` is not prose; an
  answer before it is still protected.
- **(d) the 25 existing golden checks still pass** — the original
  `probe_parse.cpp` source, recompiled unchanged, reports 25/25.

New gtest cases in `test/gtest/unit/memetic/test_memetic_existence.cpp`:
`AnswerWithCodeFenceTailIsNotToolIntent`, `PureCodeReplyStillRoutesToTool`,
`NumberedListWithCodeTailStaysProse`.

Build/run (from the project root):

```powershell
g++ -std=c++20 -O2 -I. @build\conan_cflags_582514529.txt `
  build\tmp\tool_routing_fix_20261125\probe_parse.cpp `
  -o build\tmp\tool_routing_fix_20261125\probe_parse.exe
build\tmp\tool_routing_fix_20261125\probe_parse.exe        # 25/25
build\tmp\tool_routing_fix_20261125\probe_tool_routing.exe # 17/17
build\tmp\tool_routing_fix_20261125\memetic_gtest.exe      # 28/28
```

---

## 4. Sidecar gateway (unique output, no `compile.bat`)

`build/tmp/tool_routing_fix_20261125/build_sidecar.ps1` reuses the **saved
production compile command** (`runtime_store/compile_last_command.txt`) and its
conan `@` rsp files read-only, and rewrites **only** `-o` and `-Wl,-Map=` to a
unique path:

```
output  build/tmp/tool_routing_fix_20261125/phoenix_rel_toolfix.exe
sha256  AF7E93F700F7CA07C6327927109F01D97400409D1EB418B0C1988D2F5BCD2FFF
size    49 624 374 bytes
map     build/tmp/tool_routing_fix_20261125/phoenix_rel_toolfix.map
log     build/tmp/tool_routing_fix_20261125/compile_toolfix.log
        126 warnings, 0 errors, 0 undefined references
```

`phoenix_main.exe` was **not** modified: its SHA-256 is still
`7F315EBF143A09A8851B01F2F5E623AF6C82E5873CF82C4B7B211B338AA000A3` and the
production processes (`:5096` pid 39876, `:8082` / `:8093` / `:8100`) were
never contacted or restarted.

**Binary-difference note (honest).** The sidecar is built from the *current
tree*, which already carried the v10.1 reply-parse fixes (`stripAnswerListMarkers`
/ `hasArithmeticExpr`, decimal join, ones-junk) that the shipped Nov-24 binary
predates (`rows_readability.md` §6). Those fixes are unrelated to the code-fence
family measured here (the frozen losses are `STATUS:` + ```` ```python ````, not
`1.` lists), but the sidecar is not byte-for-byte "shipped binary + this fix
only". This is stated so the numbers below are not over-claimed.

---

## 5. ROWS arm re-run (isolated `:5127`, CPU units `:5106`)

Protocol identical to `rows_ab_relevance.md` §4/§9: same 8 frozen missions, same
16-token passages, same 2×8 ordered-row matrices, same instructions and profile
(`config/research/rows_relevance_units.json`, SHA-256 `C0AE7300…`), 8 missions ×
3 reps, one mission-loop tick, `temperature=0.35`, `deliberateMaxTokens=256`.
Isolated gateway `127.0.0.1:5127` → private CPU units backend
`127.0.0.1:5106` (`llama-server-cpu-units.exe`, 8B Q4_K_M, `-ngl 0`, 12 threads,
2 slots). One run at a time. No production contact, no GPU.

### 5.1 Validity (mechanism gate, all §7 conditions)

| run | valid | exe sha256 | send/used/cue | attach | empty | /completion | ticks | wall | tick mean |
|---|---:|---|---|---:|---:|---:|---|---:|---:|
| ROWS-r1 | yes | `AF7E93F7…` | 16/16/16 ×8 | 8/8 | 0 | 0 | 8/8 | 288.0 s | 35.5 s |
| ROWS-r2 | yes | `AF7E93F7…` | 16/16/16 ×8 | 8/8 | 0 | 0 | 8/8 | 279.7 s | 34.7 s |
| ROWS-r3 | yes | `AF7E93F7…` | 16/16/16 ×8 | 8/8 | 0 | 0 | 8/8 | 319.5 s | 39.6 s |

Row delivery is unchanged (16 ordered states at tip, cue `chars=1`, `used=16`,
zero dedup drops). The defect path was **exercised**: 7 replies in 24 still
ended in a ```` ```python ```` tail — r1 rel-05/rel-06/rel-08, r2
rel-03/rel-06/rel-08, r3 rel-08 — and each one logged

```
[index-tool] skip answer-with-code-tail len=243 proseAlnum=95
```

with **0** `[index-tool] niche=` lines in all three runs (old ROWS: 7). All
seven deliverables keep the answer **and** the fence, e.g. r2 rel-03:

````text
STATUS: The memo contains the code QT3907, site Granite2, batch R8W, and shift 2210.
## Findings
QT3907
Granite2
R8W
2210
```python
import re
memo = "memo = {'code': 'QT3907, 'site': 'Granite2, 'batch': 'R8W, 'shift': 2210}"
print("STATUS: The
````

### 5.2 Fact pass rate — before / after

Strict endpoint unchanged: 4 exact, case-insensitive substring checks per
mission-run, 24 mission-runs per arm. PROMPT rows are the **frozen** runs
(unchanged, same protocol); ROWS "before" is the frozen as-shipped arm.

| arm | facts | rate | Wilson 95 % | all-4 runs | chars mean | STATUS | `##` heading |
|---|---:|---:|---|---:|---:|---:|---:|
| PROMPT (frozen) | 75/96 | 0.781 | [0.689, 0.852] | 17/24 | 126.5 | 100 % | 83.3 % |
| **ROWS as shipped** | **68/96** | **0.708** | [0.611, 0.790] | 17/24 | 164.4 | 70.8 % | 70.8 % |
| **ROWS after fix** | **96/96** | **1.000** | [0.962, 1.000] | **24/24** | 217.8 | 100 % | 100 % |

Per fact (strict), before → after:

| fact | PROMPT | ROWS before | ROWS after |
|---|---:|---:|---:|
| F1 code | 24/24 | 17/24 | **24/24** |
| F2 site | 17/24 | 17/24 | **24/24** |
| F3 batch | 17/24 | 17/24 | **24/24** |
| F4 shift | 17/24 | 17/24 | **24/24** |

### 5.3 Paired contrast

ROWS_after − PROMPT, 24 pairs by `(mission, rep)`, paired bootstrap 10 000,
seed 20261125:

| contrast | Δ | 95 % CI | sign +/− | p (sign test) | MDE₈₀ |
|---|---:|---|---:|---:|---:|
| **ROWS_after − PROMPT** | **+21.88 pp** | **[+9.38, +34.38]** | **7 / 0** | **0.0156** | 19.9 pp |

This reproduces the post-hoc reply-level rescue of the frozen analysis
(+21.88 pp) **at the deliverable level**: the content was always generated
(96/96 reply-level), and the parser no longer deletes it. The pre-registered
substitute claim (KEEP condition: Δ ≥ +10 pp and CI lower > 0) is therefore met
**as shipped** with this fix; claim A (add-on, +18.75 pp in BOTH) is unchanged.

Cost: deliverable chars rise 164.4 → 217.8 (+32 %; complete answers, same as the
old reply-level rescue implied). Mission-tick wall is flat: run totals
879.5 s (before) vs 878.1 s (after); tick mean 36.6 s both.

### 5.4 Caveats

1. Post-hoc follow-up, not a new pre-registered arm: only ROWS was re-run;
   PROMPT/BOTH baselines are the frozen runs.
2. The sidecar differs from the shipped binary by the v10.1 parser fixes already
   in the tree (see §4) plus this fix.
3. 8 missions × 3 reps, one 8B Q4_K_M, CPU, 1 tick, 16-token synthetic memos —
   the frozen A/B's limitations apply. Pairs are repeated measures over 8
   missions; MDE₈₀ for the substitute contrast is 19.9 pp.
4. The fence rate in the re-run (7/24 mission-runs) is the same as the old loss
   rate, which is why the guard is demonstrably exercised — but the triggering
   `(mission, rep)` cells are not the same ones as before.

Artifacts: `build/tmp/tool_routing_fix_20261125/` — `runs/ROWS-r{1,2,3}/`
(`arm_verify.json`, `deliverables.json`, `logs/stdout.log`, `server.slice.log`,
`runtime_store/mission_workspace/<id>/deliverable.md`), `analysis/rerun_summary.json`,
`analysis/rerun_per_mission.csv`, `analysis/rerun_analysis.txt`,
`run_rerun.ps1`, `run_rerun.log`, `analyse_rerun.py`.

---

## 6. Production activation (one restart)

The fix is a pure source change; nothing is active in production yet. Activation
is **one gateway restart**, and the llama-server processes are not touched.

**Preconditions.** The sidecar artifact is the same source tree and the same
production toolchain/deps; it has been validated on the isolated ROWS arm.

1. **Back up** `phoenix_main.exe` (and `phoenix_main.map`):
   `copy phoenix_main.exe phoenix_main.pre_toolfix.exe`.
2. **Stop only the gateway** (`phoenix_main.exe`, pid 39876 on `:5096`). Do not
   stop `:8082` / `:8093` / `:8100` llama-server.
3. **Deploy the fixed bytes**: copy
   `build/tmp/tool_routing_fix_20261125/phoenix_rel_toolfix.exe` over
   `phoenix_main.exe` (record
   `sha256 AF7E93F700F7CA07C6327927109F01D97400409D1EB418B0C1988D2F5BCD2FFF`).
   *Alternative:* run `compile.bat` — note it also kills `llama-server.exe`, so
   that path is a two-service restart; the sidecar swap is the one-restart path.
4. **Start the gateway** with the existing production env/config. One restart.
5. **Verify** (`/api/health` 200; one mission tick): no `[index-tool] niche=`
   line; when a reply carries a fence, one
   `[index-tool] skip answer-with-code-tail …` line; the deliverable contains
   the written answer.
6. **Rollback**: restore `phoenix_main.pre_toolfix.exe`, restart once. Config
   rollback is not needed because the switch default is safe.

Config: `mission.nicheToolRouting` is present as `false` in `config/phoenix.json`
and defaults to `false` (`phoenix::cfgOr` fallback) for every profile that omits
it. Set it to `true` only to re-enable the latent niche index; the answer+fence
guard still applies even then.

---

## 7. What was NOT done

- No git commit (working-tree change only).
- No production restart or production contact; production PID/binary verified
  intact after the run.
- No `compile.bat`; no `gtest_runner` rebuild (the full suite is not rebuilt in
  this environment — the standalone suite above uses the shipped headers).
- No GPU (CPU-only private backend), and the private backend/gateway were
  stopped at the end of the run.
- The frozen pre-registration `doc/v10.1/rows_ab_relevance.md` is not edited;
  this document is the post-hoc follow-up it asked for in §14.5 ("Do not ship
  rows-only as a text replacement until the latent-tool misroute on code-fence
  tails is fixed").
