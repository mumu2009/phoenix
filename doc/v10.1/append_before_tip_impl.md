# Append-before-tip: vendor merge order + gateway plumbing (v10.1)

Status: **implemented, isolated, primary gate: G1 PASS / G2 mechanically FAIL /
G3 PASS / G4 PASS → pre-registered gate PASS=False** (G2's raw-zero control is
non-neutral; see §5.0–§5.1).  The pre-registered **exploratory 0.55-norm arm
preserves the content effect** (rows-only 53.0%/46.0% vs raw gold 55.0%/46.0%;
`gold_scaled − no_units` +26.5/+21.5 pp, CI lower > 0), so
`io.matrix.rowNormTarget=0.55` is accepted; decision: window-5 recipe =
append-before-tip + 0.55 + K=8/16 + 4096 media rows only (§5.3.1).  Production
defaults unchanged (`io.matrix.unitPosition` stays `instruction_head`),
production gateway/llama-servers were **not** restarted, `compile.bat` was
**not** run.

Date: 2026-11-22 (Asia/Shanghai).  Scope: the vendor `/phx/generate` merge seam,
the canonical patch/hash truth, the gateway placement knob, and the A2 rig
acceptance gate.

## 0. The finding this implements

The A2 rig (`doc/v10.1/unit_row_utility_rig.md`) showed the binding constraint was
**placement**, not row content or the projector:

| arm (K=16, temp 0) | prepend (old) | append-before-tip (simulated) |
|---|---|---|
| rows-only gold | 0/25 (0%) | **15/25 (60%)** |
| rows-only shuffled | 0/25 (0%) | 0/25 (0%) |
| rows-only Δ (Newcombe 95%) | 0.0 pp [−13.3, +13.3] | **+60.0 pp [+36.6, +76.6]** |
| overall gold | 46.0% | **80.0%** |
| overall shuffled | 50.0% | 36.0% |
| overall Δ (Newcombe 95%) | −4.0 pp [−22.7, +15.1] | **+44.0 pp [+25.0, +58.7]** |

The model copies row content when the rows sit immediately before the generation
position (` peach peach`, ` rice rice`).  The rig simulated that with the
server's `hidden` input (`[text_hidden, rows, text_hidden[-1]]`); the product seam
is the `context_units` merge inside `/phx/generate`, which only prepended.  This
change makes the product seam able to reproduce the rig construction.

## 1. Design

### 1.1 Vendor seam (`/phx/generate`, `examples/server/server.cpp`)

The request already carries `context_units` / `memory_units` / `gnn_units`.  It now
also consumes `unit_position` (the gateway has sent this field since A1, but the
old server ignored it):

| `unit_position` | merge order | positions | response |
|---|---|---|---|
| `instruction_head` (default), anything unknown | `[units..., text...]` | `K + text` | `unit_position="instruction_head"`, `unit_tip_repeated=0` |
| `tip`, `append_before_tip` | `[text..., units..., text_tip]` | `K + text + 1` | `unit_position="tip"`, `unit_tip_repeated=1` |

`text_tip` is a byte-for-byte copy of the last text hidden row (the state the
model would have sampled from), so generation is still anchored on the text.  This
is exactly the A2 rig's `[text_hidden, gold_rows×K, text_hidden[-1]]`.  The default
branch is the old code path unchanged; only an explicit `tip` request pays the
extra position.  The context-budget check includes the extra `+1`.

Pre-flight on the rebuilt server (item A020, gold, K=16):

| request | server response | text |
|---|---|---|
| native `content` + `unit_position=tip` | `used=16`, `tip_repeated=1`, `unit_position=tip` | ` peach peach` ✓ |
| old rig `hidden=[text,rows,tip]` | `used=0`, `tip_repeated=0` | ` peach peach` ✓ (identical) |
| default (no `unit_position`) | `used=16`, `tip_repeated=0`, `instruction_head` | `1.` (old prepend artefact) |

### 1.2 Gateway (`module_overrides/llama_split_backend_client.cpp`)

- `io.matrix.unitPosition` (env `AI_IO_MATRIX_UNIT_POSITION`) already existed with
  default `instruction_head`; it is now **honoured by the server** instead of being
  plumbing-only.  `append_before_tip` is normalised to `tip`.
- The placement is sent only when rows were actually pooled (`used > 0`).
- Budget accounting reserves the extra repeated-tip position when placement is
  `tip` (both the slot budget in `poolPayloadUnitRows` and the prompt-fit estimate
  in `estimateUnitSoftPositions`); the prepend budget is unchanged.
- The per-request line now records placement and the server's effective order:
  `[io-matrix] delivery sent=… used=… skipped=… require_delivery=… placement=tip
  effective=tip tip_repeated=1`.
- If a config asks for `tip` but the server is too old (ignores the field), the
  gateway logs `[io-matrix] placement-mismatch requested=tip
  effective=instruction_head action=server-did-not-honour-tip` instead of silently
  serving a prepend run as if it were a tip run.
- `unit_position` is also passed through from `inferenceOptions` for direct
  callers (`applyGenerateInferenceOptions`).
- Research profile `config/research/append_tip_gate.json` opts in (`unitPosition:
  "tip"`, `requireDelivery: true`).  `config/phoenix.json` remains
  `instruction_head`.

## 2. Diff (essence)

Canonical patch stat after this change:

```
 10 files changed, 1295 insertions(+), 11 deletions(-)
 examples/server/server.cpp | 780 ++++++++++++++++++++++++++++++++++++++++++++
```

Vendor hunk (the new placement block, abridged):

```cpp
std::string unit_position_used = "instruction_head";
int32_t unit_tip_repeated = 0;
{
    std::string unit_position = "instruction_head";
    if (body.contains("unit_position") && body.at("unit_position").is_string())
        unit_position = body.at("unit_position").get<std::string>();
    const bool append_before_tip =
        (unit_position == "tip" || unit_position == "append_before_tip");
    unit_position_used = append_before_tip ? "tip" : "instruction_head";
    /* ... collect unit_rows (unchanged), context_units_used / skipped ... */
    if (context_units_used > 0) {
        const int32_t extra = append_before_tip ? 1 : 0;   /* repeated text tip */
        if ((int64_t) context_units_used + extra + n_prompt_tokens + max_tokens > n_ctx)
            return error("context_units do not fit the context budget");
        if (!append_before_tip) {
            /* legacy: [ units..., text... ] */
        } else {
            /* [ text..., units..., text_tip ] */
            const float * tip = prompt_hidden.data() + (n_prompt_tokens - 1) * n_embd;
            ...
            unit_tip_repeated = 1;
        }
        n_prompt_tokens += context_units_used + extra;
    }
}
```

Response adds `unit_position` and `unit_tip_repeated`; stderr logs
`[phx] unit_position=… units=… tip_repeated=…`.

Gateway diff: placement normalisation, budget `+1` for tip, per-request
`placement=/effective=/tip_repeated=` logging, old-server mismatch warning,
`unit_position` passthrough.  No changes to the default path's payload.

## 3. Canonical patch + acceptance

| item | value |
|---|---|
| canonical patch | `llama_server_mods/phoenix_vendor_733dd8df.patch` |
| patch size / sha256 | **71,611 bytes** / `8279e9d9f89291391898bee8d615bb834181d435740b20d7351c586e184c1736` |
| changed vendor file | `examples/server/server.cpp` 222,373 bytes, sha256 `ecf4c911dfe7bf81c44b29c2ee4de06afcef9a7b233722e834f329cf6c2a5ab2` |
| hash truth | `llama_server_mods/vendor_733dd8df.sha256.json` (updated; other 9 files unchanged) |
| acceptance | `tools/vendor_patch_verify.ps1` → **RESULT: PASS** (pristine `733dd8dfc0` + patch reproduces the tree byte-for-byte, 10 files) |
| evidence | `build/tmp/vendor_patch_verify/last_result.json` |

The old canonical sha (`3ab8d108…`, 68,960 bytes) is superseded; the previous
server.cpp hash was `bbc1b188…` (219,722 bytes).  `doc/v10.1/vendor_patch_stack.md`
was updated with the new values.

## 4. Server rebuild recipe (isolated, no production binary touched)

Why a manual link: production **:8100 runs `build-gcc/bin/llama-server.exe`**
(pid 17624).  Ninja's normal `llama-server` target would try to overwrite that
locked, production-owned file.  Instead we compile the patched TU and link a new
binary name:

```powershell
$b = "outsides\llamacpp\build-gcc"
# 1) compile only the patched server TU (existing llama/ggml libs are current)
ninja -C $b -j 1 examples/server/CMakeFiles/llama-server.dir/server.cpp.obj
# 2) link a NEW binary name (never bin\llama-server.exe)
Push-Location $b
g++ -O3 -DNDEBUG examples/server/CMakeFiles/llama-server.dir/server.cpp.obj `
    -o bin\llama-server-units2.exe common/libcommon.a -lws2_32 `
    src/libllama.a ggml/src/ggml.a ggml/src/ggml-cpu.a ggml/src/ggml-base.a `
    C:/msys64/mingw64/lib/libgomp.dll.a C:/msys64/mingw64/lib/libmingwthrd.a `
    -lkernel32 -luser32 -lgdi32 -lwinspool -lshell32 -lole32 -loleaut32 `
    -luuid -lcomdlg32 -ladvapi32
Pop-Location
```

| artifact | value |
|---|---|
| binary | `outsides/llamacpp/build-gcc/bin/llama-server-units2.exe` |
| sha256 / bytes | `19c5dc4f2227bbaf16ba65fefbefbdafa7a6e7fdc892a4b7c2b48a1bf2366a66` / 7,740,207 |
| start (isolated) | `llama-server-units2.exe -m GGUF_models/blobs/sha256-667b0c19… -host 127.0.0.1 -port 8103 -ctx-size 2048 -parallel 1 -threads 8 -n-gpu-layers 0 -dev none` |
| gate ports | `:8103` (K=16) and `:8104` (K=8), each one model, `--parallel 1` |

Isolation checks actually run: `netstat` confirmed `:8103/:8104` free before bind;
`Get-Process cc1plus,g++` was checked before building (one unrelated gtest compile
was running; our build used `-j 1`); production `:5096/:8082/:8093/:8100` were
never sent traffic and their processes were not touched; no `compile.bat`.

## 5. Acceptance gate (A2 rig, rebuilt server)

Protocol (pre-registered before the run): `tools/unit_row_rig.py run --placement tip`,
200 items (100 rows-only `arbitrary`, 60 `arith`, 40 `factual`), temperature 0,
seed 0, `max_tokens=2`, newline stop, arms `no_units/gold/shuffled/zero`, K=8 and
K=16.  The tip payload is the **native product seam** (`content` +
`context_units` + `unit_position="tip"`), not the old `hidden` simulation.
Raw JSONL: `build/tmp/append_tip_impl/results_tip_k16.jsonl`,
`results_tip_k8.jsonl`; summary: `build/tmp/append_tip_impl/gate.json` via
`tools/unit_row_tip_gate.py`.

The 200-item run was split by an external build-measurement window, so it has two
phases.  Phase 1 (00:05–00:14) ran K=16 on `:8103` and K=8 on `:8104`
concurrently, two servers × 8 threads.  Phase 2 (from 00:35:15, after the Lead
declared the box free) **resumed the same JSONL files** on **one** server
(`--threads 8 --parallel 1`), K=16 first then K=8.  Records carry their own
selection key `(item, arm, K, placement)` so no record was recomputed; the five
arms, item set, run seed, temperature and stopping rules are identical across
phases.  Phase-1/phase-2 overlap with other work is recorded in §5.2.

Gate (pre-registered):
- **G1**: overall `acc(gold) − acc(shuffled) ≥ +10 pp` and Newcombe 95% CI lower > 0,
  on **both** K.
- **G2**: `|acc(zero) − acc(no_units)| ≤ 5 pp` on both K.
- **G3**: provenance: every row-bearing record reports `unit_position="tip"`,
  `unit_tip_repeated=1`, `context_units_used==K`, `skipped==0`.
- **G4** (replication): rows-only `gold − shuffled ≥ +10 pp` with CI lower > 0 on
  both K at n=100 (the A2 rows-only result was n=25).

### 5.0 Primary results (locked 5-arm gate, n=200, 1000 requests/K, temp 0)

Per-arm accuracy (`correct/n`, n=200; rows-only is the 100-item `arbitrary` family):

| arm | K=8 | K=16 | rows-only K=8 | rows-only K=16 |
|---|---|---|---|---|
| `no_units` | 100/200 = **50.0%** | 100/200 = **50.0%** | 0/100 = 0% | 0/100 = 0% |
| `gold` | 143/200 = **71.5%** | 155/200 = **77.5%** | 46/100 = **46.0%** | 55/100 = **55.0%** |
| `shuffled` | 87/200 = 43.5% | 79/200 = 39.5% | 0/100 = 0% | 0/100 = 0% |
| `zero` | 54/200 = 27.0% | 58/200 = 29.0% | 0/100 = 0% | 0/100 = 0% |
| `random_scaled` (exploratory) | 68/200 = 34.0% | 58/200 = 29.0% | 0/100 = 0% | 0/100 = 0% |

Pre-registered gate:

| check | K=8 | K=16 | verdict |
|---|---|---|---|
| **G1** gold − shuffled | **+28.00 pp**, Newcombe [18.42, 36.85], McNemar p=3.2e−15 | **+38.00 pp**, Newcombe [28.67, 46.36], p=2.7e−23 | **PASS (both K)** |
| **G2** zero − no_units | **−23.00 pp**, CI [−31.91, −13.52] | **−21.00 pp**, CI [−30.02, −11.45] | **FAIL (both K)** |
| **G3** provenance | native tip rate = **1.000**; used=K, skipped=0 for every row-bearing record | same | **PASS** |
| **G4** rows-only gold − shuffled | **+46.00 pp**, CI [35.86, 55.74], n=100 | **+55.00 pp**, CI [44.57, 64.39], n=100 | **PASS (both K)** |

Mechanical verdict: **G1 PASS, G4 PASS, G3 PASS, G2 FAIL → the pre-registered
gate is FAIL.** Per the frozen rule ("if the hygiene check fails, even if gold
wins, the position itself is interfering and the gain cannot be attributed to
content"), the mechanical label is *position-not-neutral*.  The data do **not**
support "the row channel is dead": gold vs shuffled are both raw hidden rows of
the same magnitude and differ only in content, and the rows-only family moves
from 0/100 (three controls) to 46–55/100 (gold).  Section 5.1–§5.3 addresses
what the zero control actually conflates.

Supporting hygiene numbers: `shuffled − no_units` = **−10.50 pp**
[−19.96, −0.76] at both K (raw wrong-content rows are near-neutral; the small
loss is on factual/arith, where no rows are needed);
`random_scaled − no_units` = **−21.0 pp** at both K (contentless 0.55-norm rows
are as destructive as zeros); `gold − no_units` = +21.5 pp (K=8) / +27.5 pp
(K=16).

Run provenance: 2000/2000 requests, 0 failures; `context_units_used` exactly
K for every row-bearing record; `context_units_skipped=0`; `unit_tip_repeated=1`
and `unit_position="tip"` in 1600/1600 row-bearing responses.

### 5.1 Exploratory norm-matched random control (pre-registered 2026-11-22T00:15+08:00, before the resumed run)

G2's raw-zero arm answers "does a degenerate zero prefix hurt?", not "does an
otherwise contentless row of realistic magnitude hurt?".  Zero rows are far
outside the token-embedding distribution (norm 0 vs ~0.55 target), while the
production gateway rescales every position to `io.matrix.rowNormTarget=0.55`
(and never amplifies zeros).  A **new exploratory arm** isolates that:

- Construction: per item and per K, 16 independent 4096-d `N(0,1)` vectors,
  L2-normalised to **norm 0.55** (matching the production row-norm target), no
  task content, rounded to 6 decimals; deterministic seed derived from the
  item id (`stable_int(item_id+":random_scaled", 20261122)`) so resume is exact.
- Request: `content` + `context_units` + `unit_position="tip"` (same native seam
  and item set as the primary arms; K=8 and K=16).
- Metrics: `random_scaled − no_units` and `random_scaled − shuffled` (Newcombe
  95% CI), overall and rows-only.
- Status: **EXPLORATORY**.  It does **not** change G1–G4 or the mechanical
  verdict; it only separates "row magnitude/shape is disruptive" from "row
  content is decodable".  If random_scaled ≈ no_units while gold ≫ shuffled,
  the content-specific reading is supported; if random_scaled hurts like zero,
  the tip channel is magnitude-sensitive regardless of content.
- **Result (n=200 per K, primary table §5.0):** random_scaled = **34.0%**
  (K=8) / **29.0%** (K=16) overall, **0/100 rows-only** at both K;
  `random_scaled − no_units` = **−21.0 pp** [−30.02, −11.45] at both K.  A
  contentless 0.55-norm row is **as destructive as a zero row** (template leaks,
  empty outputs, apologies).  The content-specific reading is therefore not
  "any 0.55 row helps": the `gold_scaled` arm below shows that the same 0.55
  magnitude carrying the right direction does help.

### 5.2 Run window and load

| item | value |
|---|---|
| server | `llama-server-units2.exe`, pid 38264, `--host 127.0.0.1 --port 8103 --ctx-size 2048 --parallel 1 --threads 8 --n-gpu-layers 0 -dev none` |
| start | **2026-11-22T00:05** phase 1 (two servers, partial); **02:15:27** phase 2 relaunch (single server). buildspeed block ended 00:23:59; resumed only after the Lead's "measurement window free". |
| runs | K=16 first, then K=8, sequential on the same server |
| window / end | phase 2: K=16 **02:15:27 → 02:58:15** (42.8 min), K=8 **02:58:15 → 03:36:01** (37.8 min), `main_gate.done` 03:36:01; total 80.6 min. Phase 1 partial: 00:05–00:14. |
| exploratory window | **03:55:21 → 04:21:49** (26.5 min), same server (`--threads 8`), 500/500 requests, 0 failures: gold_scaled 200+200, gold_norm25 50+50; `exploratory.done` 04:21:49. |
| overlap note | phase 1 used two servers (:8103/:8104, 8 threads each) and overlapped buildspeed; phase 2 (all final numbers) used **one 8-thread server** on an otherwise free box. The first relaunch as a tool-managed job was silently killed at a turn boundary at 00:38 (173 records); the final runner was a detached OS process (pwsh pid 28588), which completed. |

### 5.3 Exploratory production-norm controls (pre-registered 2026-11-22T00:37+08:00, before running)

The A2 effect was obtained with **raw** hidden rows (L2 norm ≈ 24), while the
gateway rescales every unit position to `io.matrix.rowNormTarget = 0.55`.  The
random_scaled probe showed that a *contentless* 0.55-norm row is destructive
(template leaks / empty output), so norm is not a free parameter.  Two
**EXPLORATORY** arms (run only after the locked 5-arm gate finishes; they do not
change G1–G4):

1. `gold_scaled` — the same gold row as the `gold` arm, rescaled to L2 norm
   **0.55** (the production target).  All 200 items, K=16 then K=8, separate
   JSONL files so the primary table stays clean.  Pre-registered reading
   (Lead's decision rule):
   - rows-only `gold_scaled − no_units ≥ +30 pp` → direction/content carries the
     effect at 0.55; the production norm is acceptable;
   - `gold_scaled` ≈ `shuffled`/`no_units` → **`rowNormTarget=0.55` is the wrong
     calibration**; revisit it (raw-norm target or a per-model calibrated scale)
     before any product claim.
2. `gold_norm25` — the same gold row rescaled to L2 norm **2.5**, for a
   dose-response point.  Pre-registered subset: the 50 items at indices
   `0,4,8,…,196` of `items.json` (the same 50-item subset as the A2 K/placement
   runs), K=16 and K=8.  Combined with the raw `gold` arm (≈24) and
   `gold_scaled` (0.55) on the same items, this gives the dose-response
   {0.55, 2.5, ≈24} rather than two isolated points.  Reported for overall and
   rows-only with Newcombe 95% CI / McNemar; descriptive only.

#### 5.3.1 Result: 0.55 preserves the content effect (decision-rule outcome)

Run: detached process, one `units2` server (`:8103`, `--threads 8 --parallel 1`),
**2026-11-22T03:55:21 → 04:21:49** (26.5 min), 500/500 requests, 0 failures
(200 + 200 `gold_scaled`, 50 + 50 `gold_norm25`).  Files:
`results_goldscaled_k{16,8}.jsonl`, `results_goldnorm25_k{16,8}.jsonl`;
analysis `gate_all.json`, `norm_sweep.json`.

`gold_scaled` (gold row rescaled to 0.55) vs raw `gold` (≈24):

| arm | K=16 overall | K=16 rows-only | K=8 overall | K=8 rows-only |
|---|---|---|---|---|
| `gold` (raw ≈24) | 155/200 = 77.5% | 55/100 = 55.0% | 143/200 = 71.5% | 46/100 = 46.0% |
| `gold_scaled` (0.55) | 153/200 = **76.5%** | 53/100 = **53.0%** | 143/200 = **71.5%** | 46/100 = **46.0%** |
| difference | −1.0 pp | −2.0 pp | 0.0 pp | 0.0 pp |

Paired against controls (Newcombe 95%): `gold_scaled − shuffled` = **+37.00 pp**
[27.62, 45.43] at K=16 and **+28.00 pp** [18.42, 36.85] at K=8;
`gold_scaled − no_units` = **+26.50 pp** [17.16, 35.20] and **+21.50 pp**
[11.97, 30.49].  Rows-only `gold_scaled` is 53.0% / 46.0% while all controls are
0% → the pre-registered decision rule (**rows-only ≥ +30 pp over no_units**) is
met at both K.  **Verdict: `io.matrix.rowNormTarget = 0.55` preserves the
content effect; the production norm is acceptable.**

Dose–response on the pre-registered 50-item subset (n=50 overall, n=25
rows-only), K=16 / K=8:

| row norm | overall K=16 | rows-only K=16 | overall K=8 | rows-only K=8 |
|---|---|---|---|---|
| raw ≈24 (`gold`) | 80.0% | 60.0% | 72.0% | 48.0% |
| **0.55 (`gold_scaled`)** | **78.0%** | **56.0%** | **70.0%** | **44.0%** |
| 2.5 (`gold_norm25`) | 64.0% | 36.0% | 54.0% | 32.0% |
| `no_units` | 50.0% | 0% | 50.0% | 0% |
| `shuffled` | 38.0% | 0% | 46.0% | 0% |

Order: **0.55 ≈ raw (≈24) ≫ 2.5**.  The 2.5 point is n=50 (25 rows-only) and is
descriptive, not a powered comparison; it shows the relation is not monotone, so
"closer to raw is better" is not supported — the production 0.55 is the right
choice of the tested points.  The contrast with `random_scaled` (also 0.55 but
contentless, −21 pp vs no_units) shows that at 0.55 the **direction/content**
matters, not the magnitude alone.

**Decision (Lead, 2026-11-22):** window-5 recipe = **append-before-tip +
`rowNormTarget=0.55` + K=8/16 + 4096-d media rows only (`send128` stays false)**.

## 6. Remaining product risk (honest)

1. **The primary gate validates the server seam with RAW rows; the exploratory
   arm validates the 0.55 scale, but not the full gateway payload.**  The rig
   sends repeated hidden rows directly.  The gateway dedups near-identical rows
   (`io.matrix.dedupCos=0.99`), pools to K gist/block means, and rescales to 0.55
   (`io.matrix.rowNormTarget`).  `gold_scaled` (§5.3.1) proves content survives
   the 0.55 rescale (raw vs 0.55 within 1–2 pp), but **pooling/dedup of real
   matrix rows** and a real mission prompt still need a gateway A/B (the E2E seam
   proof covers delivery, not quality).  The `random_scaled` result (−21 pp)
   warns that contentless 0.55 rows are disruptive, so an A/B must compare real
   rows against a norm-matched random control, not against "no rows" alone.
2. **Single model/quantisation** (Llama-3.1-8B-Instruct Q4_K_M, CPU) and synthetic
   one-liner prompts.  Direction/effect size should be re-checked on the production
   CUDA :8082 model before a product claim.
3. **Copying vs reasoning.** The mechanism is recency copying: single-token answers
   copy cleanly (` peach peach`), multi-token answers copy only the final token.
   Tip placement makes rows readable, not understood.  A trained adapter/projector
   is still the path for "use the row as a fact" rather than "echo the row".
4. **One extra position per tipped request** (the repeated text tip).  The gateway
   now reserves it in both budget paths, but tight slot contexts (`slotCtxTokens`)
   lose one more token than prepend.
5. **`pack_prompt` interaction.** The Jacobi/pack path blends earlier hidden rows
   toward group means and only protects the last `ngram_protect_last` rows (the
   tip).  With tip placement the unit rows sit just before the protected tip and
   may be blended; the research profile sets `packPrompt=false`.  Do not enable
   both without a dedicated test.
6. **Old servers silently prepend.** Production `:8082/:8093/:8100` run binaries
   without this patch.  The gateway now logs `placement-mismatch` when `tip` is
   requested, but it does not fail the request; an A/B that forgets to point at the
   units2 server would measure prepend.
7. **KV-cache / `cache_prompt`.** Not exercised here; tip requests have a different
   prefix shape (`text+rows+tip`) and will usually miss the text-only prefix cache.
8. `tools/` is gitignored: the rig changes and gate script are workspace evidence,
   not committed artifacts (except `tools/unit_row_rig.py`, which is force-tracked).

## 6.1 What remains unproven (explicit)

1. **Production-scale A/B on the append path** — a 3-rep, real-mission A/B on the
   production CUDA `:8082` model with append-before-tip enabled.  Everything in
   this doc is CPU, synthetic one-liners, n=200; direction and effect size must
   be re-measured on the product model and prompts.
2. **Gateway pooled rows, not raw repeated rows.**  The gate sends the A2 rows
   directly.  The gateway dedups (`dedupCos=0.99`), pools (gist/block means) and
   normalises to 0.55.  `gold_scaled` validates the *norm*, not the pooling/dedup;
   a real-matrix gateway A/B is still required.
3. **A4 128-d rows / `send128`.**  The 128→4096 projector is still not good enough
   (`doc/v10.1/a1_unit_delivery.md` §2.2); `send128` stays `false`.  Text missions
   still produce 128-d rows that are dropped, so this change alone does not make
   text-mission rows usable.
4. **Real matrix semantics vs synthetic items.**  A2 rows are "the answer's own
   hidden state".  Whether a visual/audio matrix row (concept space) copies a
   task-relevant token as reliably is unknown; "row content is decodable" is not
   "the concept is useful".
5. **Copying vs reasoning.**  Gold rows are echoed (` peach peach`); multi-token
   answers copy only the final token.  This is a recency/copy channel, not
   understanding; a trained adapter/projector is the path to "use the row as a
   fact".
6. **Position not neutral.**  G2 fails mechanically: zero/random-0.55 rows hurt
   factual/arith.  Any product A/B must include a norm-matched random control,
   not just "no rows", or a regression caused by contentless rows can look like a
   content effect.
7. **K and placement scope.**  Only K=8/16 and this one tip layout were tested;
   the `pack_prompt` interaction (§6 item 5), KV-cache reuse and latency/payload
   cost (≈615 KB/request in A2) are not characterised for production.
8. **Old-server safety.**  A `tip` config pointed at an unpatched server silently
   prepends; the gateway logs `placement-mismatch` but does not fail the request.
9. **G2 mechanical verdict stands.**  The primary pre-registered gate is
   **FAIL** as written; the 0.55 preservation is an exploratory result, not a
   re-run of the frozen gate.

## 7. Exact file list for the Lead to commit

Main repo `E:\079\v6.0Alixander\phoenix`.  `git status` for these paths is clean
except exactly what is listed.

Tracked (no `-f` needed):

| file | status | why |
|---|---|---|
| `llama_server_mods/phoenix_vendor_733dd8df.patch` | **M** | canonical patch, sha256 `8279e9d9f89291391898bee8d615bb834181d435740b20d7351c586e184c1736` (71,611 B), adds `PHOENIX_UNIT_POSITION` |
| `llama_server_mods/vendor_733dd8df.sha256.json` | **M** | `examples/server/server.cpp` = 222,373 B / `ecf4c911…`; other 9 files unchanged; `vendor_patch_verify.ps1` PASS |
| `module_overrides/llama_split_backend_client.cpp` | **M** | the **only** gateway file changed: `tip`/`append_before_tip` honouring, `+1` reserved tip position (both budget paths), per-request `placement=/effective=/tip_repeated=`, old-server mismatch warning, `unit_position` passthrough.  `main_hub_parts/112_*` and `inference_unit_pipeline.hpp` are **untouched** |
| `config/phoenix.example.json` | **M** | documents `io.matrix.unitPosition` (`instruction_head` default; `tip`/`append_before_tip` opt-in) + `_unitPositionWhy` + `_rowNormTargetWhy` (0.55 validated) |
| `config/research/append_tip_gate.json` | **A** | research profile: `unitPosition: "tip"`, `requireDelivery: true`, 0.55 norm |
| `doc/v10.1/append_before_tip_impl.md` | **A** | this document (design, patch/binary sha, gate + exploratory tables, risks, file list) |
| `doc/v10.1/vendor_patch_stack.md` | **M** | canonical patch size/sha + server.cpp truth + dated update |
| `doc/v10.1/a1_unit_delivery.md` | **M** | §2.4 "honest limit" marked superseded (default unchanged) |
| `tools/unit_row_rig.py` | **M** (already force-tracked) | native `tip` placement, provenance fields, `random_scaled`, `gold_scaled`, `gold_norm25` arms |

Ignored paths — use `git add -f` **only if** the Lead wants them committed:

| path | ignore rule | note |
|---|---|---|
| `tools/unit_row_tip_gate.py`, `tools/append_tip_preflight.py`, `tools/unit_row_norm_sweep.py` | `.gitignore:4` (`tools/`) | gate/pre-flight/dose-response analysis; small, reproducible |
| `build/tmp/append_tip_impl/` (48 files, ~1.5 MB) | `.gitignore:7` (`build/`) | raw JSONL (`results_tip_k{8,16}.jsonl`, `results_goldscaled_k{8,16}.jsonl`, `results_goldnorm25_k{8,16}.jsonl`), `gate.json`, `gate_all.json`, `norm_sweep.json`, `preflight.json`, `e2e_gateway_proof.txt`, run/progress logs/scripts |
| `build/tmp/vendor_patch_verify/last_result.json` | `.gitignore:7` | PASS evidence for the patch sha |
| `config/phoenix.json` | `.gitignore:143` | gitignored working config; the local `_unitPositionWhy` note is **not** committed and the production default is unchanged |

Not a main-repo path / not committable:
- `outsides/llamacpp/examples/server/server.cpp` (vendor checkout, `.gitignore:76`):
  the source change is represented byte-for-byte by the canonical patch; do not
  commit the vendor tree.
- `outsides/llamacpp/build-gcc/bin/llama-server-units2.exe`: build artifact,
  sha256 `19c5dc4f2227bbaf16ba65fefbefbdafa7a6e7fdc892a4b7c2b48a1bf2366a66`,
  7,740,207 B; rebuild recipe §4.

**Do not commit / do not restart:** production config defaults, production
`phoenix_main.exe`, production llama-server binaries, `:5096`/`:8082`/`:8093`/`:8100`.

## 8. Reproduction

```powershell
# 1) vendor truth
pwsh -NoProfile -File tools/vendor_patch_verify.ps1        # PASS expected

# 2) build units2 (see §4) and start ONE isolated server on :8103
#    llama-server-units2.exe -m <8B blob> --host 127.0.0.1 --port 8103 `
#      --ctx-size 2048 --parallel 1 --threads 8 --n-gpu-layers 0 -dev none

# 3) pre-flight (one item: tip == old hidden-append, default still prepend)
python tools/append_tip_preflight.py --server http://127.0.0.1:8103

# 4) locked 5-arm gate, K=16 then K=8 (resumable)
python tools/unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
  --ks 16 --arms no_units,gold,shuffled,zero,random_scaled `
  --out-jsonl build/tmp/append_tip_impl/results_tip_k16.jsonl
python tools/unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
  --ks 8 --arms no_units,gold,shuffled,zero,random_scaled `
  --out-jsonl build/tmp/append_tip_impl/results_tip_k8.jsonl

# 5) exploratory production-norm arms (after the gate)
python tools/unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
  --ks 16 --arms gold_scaled --out-jsonl build/tmp/append_tip_impl/results_goldscaled_k16.jsonl
python tools/unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
  --ks 8 --arms gold_scaled --out-jsonl build/tmp/append_tip_impl/results_goldscaled_k8.jsonl
python tools/unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
  --ks 16 --arms gold_norm25 --subset-stride 4 --out-jsonl build/tmp/append_tip_impl/results_goldnorm25_k16.jsonl
python tools/unit_row_rig.py run --server http://127.0.0.1:8103 --placement tip `
  --ks 8 --arms gold_norm25 --subset-stride 4 --out-jsonl build/tmp/append_tip_impl/results_goldnorm25_k8.jsonl

# 6) tables
python tools/unit_row_tip_gate.py --items build/tmp/unit_row_rig/items.json `
  --results build/tmp/append_tip_impl/results_tip_k16.jsonl build/tmp/append_tip_impl/results_tip_k8.jsonl `
            build/tmp/append_tip_impl/results_goldscaled_k16.jsonl build/tmp/append_tip_impl/results_goldscaled_k8.jsonl `
            build/tmp/append_tip_impl/results_goldnorm25_k16.jsonl build/tmp/append_tip_impl/results_goldnorm25_k8.jsonl `
  --out build/tmp/append_tip_impl/gate_all.json
python tools/unit_row_norm_sweep.py --items build/tmp/unit_row_rig/items.json `
  --primary build/tmp/append_tip_impl/results_tip_k16.jsonl build/tmp/append_tip_impl/results_tip_k8.jsonl `
  --goldscaled build/tmp/append_tip_impl/results_goldscaled_k16.jsonl build/tmp/append_tip_impl/results_goldscaled_k8.jsonl `
  --norm25 build/tmp/append_tip_impl/results_goldnorm25_k16.jsonl build/tmp/append_tip_impl/results_goldnorm25_k8.jsonl `
  --out build/tmp/append_tip_impl/norm_sweep.json
```
