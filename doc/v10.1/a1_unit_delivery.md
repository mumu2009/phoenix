# A1 — unit-row delivery: routing, width bridge, budget sentinel, hard delivery gate

Status: implemented, flag-gated. Base `config/phoenix.json` defaults are **unchanged**
(`main.inference.splitWhenUnits=false`, `io.decomp.send128=false`,
`io.matrix.requireDelivery=false`). This document records what changed, the
isolated delivery evidence, and the honest negative on the 128→4096 projector.

## 1. Why (restating the confirmed breaks)

| # | Break | Where |
|---|---|---|
| R1 | Missions never left the text path when the research profile disabled `llamaUseSplitBackend` **and** `splitWhenUnits` was false → `/completion` | `main_hub_parts/112_section_before_contexthint.inc` |
| R2 | Even on the split path, text missions only produce **128-d** memeSet rows (`memeSetToUnitQuery(...,128)`); `io.decomp.send128=false` + `poolPayloadUnitRows` width check dropped them, so the server saw `context_units_skipped` and the model saw nothing | `module_overrides/llama_split_backend_client.cpp`, `inference_unit_pipeline.hpp` |
| R3 | `unitSoftPositionBudget()` returned **0** for "no room" while callers read `0` as "unlimited" → over-budget payloads were sent → server HTTP 500 `context_units do not fit the context budget` → silent `/completion` fallback | same two files |
| R4 | No assertion that a tick which *prepared* positions actually *consumed* them (`context_units_used==0` was silently acceptable) | same |

## 2. What changed

### 2.1 Routing (default unchanged)
- `main.inference.splitWhenUnits` (env `AI_SPLIT_WHEN_UNITS`) was already wired in
  `112`; the split decision now goes through the pure helper
  `shouldRouteUnitsToSplit()` and a new **rows** trigger
  `unitOptionsHaveRows()` — only packets that actually carry `rows` force the
  `/phx` path (text-only packets such as tool feedback are units but carry no
  positions, so they no longer trigger it by themselves).
- Defaults: `splitWhenUnits=false`; profile overlay in a window can set it true.

### 2.2 Width bridge: 128 → 4096 (plumbing shipped, default off)
- Gateway-side projection (no server rebuild, no per-request MB JSON):
  `io.decomp.projPath` (default `config/io/unit_proj_128_4096.f32`, env
  `AI_IO_DECOMP_PROJ_PATH`). Artifact layout:
  `magic "PHXPROJ1" | int32 inDim | int32 outDim | outDim*inDim f32 row-major (out rows) | outDim f32 bias`.
- Applied **only** when `io.decomp.send128=true`; rows are projected, then pooled
  like matrix rows (`io.decomp.softPositions`). Missing/invalid artifact keeps
  128-d rows dropped with `[io-matrix] projector-missing` /
  `[io-matrix] width-none dim=128 ... action=drop`.
- Pure helpers (unit-tested): `unitWidthAction()` (`Keep`/`Project`/`Drop`),
  `unitProjectorShapeOk()`, `applyUnitProjector()`.

**Trained projector (shipped artifact, honest metrics).** Data: the only paired
set available — `build/tmp/video_meme_seg/matrix_T8_40/l2_shard_0.npz`
(40 clips × 8 frames = 320 pairs; `live128` 128-d concept rows vs `frame_means`
4096-d hidden rows from the same patched server). Closed-form ridge,
clip-grouped 5-fold CV, per-feature standardisation, global norm rescale
(`tools/train_unit_projector.py`, python3 + numpy only).

| metric | value | reading |
|---|---|---|
| raw held-out row cosine | **0.970** | looks good — but |
| global-mean-row baseline cosine | **0.9735** | the 4096-d targets are dominated by one common direction; the map essentially reproduces it |
| **off-mean (centred) held-out cosine** | **0.206** | only ~0.2 of the residual direction is linearly recoverable |
| held-out **residual R²** (off-mean) | **−0.22** | worse than predicting the mean → **no usable linear signal at this sample size** |
| clipped mean norm ratio | 0.98 | magnitude is fine (no NaN/blow-up) |

Conclusion: **the current paired data is not sufficient for a quality claim.**
`io.decomp.send128` therefore stays `false` in the base config. The artifact is
shipped so the width path is real and testable, not because it improves answers.
Metrics: `config/io/unit_proj_128_4096.json` (sha256
`9e61554f5f9843169a48251295b0d01f6e8dd8af85836183a53f24673cda6cc1`,
2,113,552 bytes).

**Exact training need (to replace this artifact):**
1. **Data**: paired `(128-d concept row, 4096-d hidden row)` for the *text*
   producer too, not only video clips: ≥ **2,000 pairs** (≥ **50 clips /
   ≥ 10 distinct classes**, since the current 40 clips are dominated by
   `dribble`-like classes) and a **clip-disjoint** held-out split. Capture path:
   run the patched `/phx/enc` on the mission/goal texts whose memeSet rows you
   intend to project, and pair with the matrix rows produced by the same
   server; store as `live128 (N,T,128)` + `frame_means (N,T,4096)` npz
   (the loader used here already reads that shape).
2. **Objective**: fit on the **mean-removed** target (`Y - Y.mean(0)`) and report
   *centred* cosine / residual R², never raw cosine (raw cosine is satisfied by
   the mean alone). Also report a shuffled-rows control.
3. **Model**: linear ridge is the baseline; if residual R² is still ≤0 at
   n≈2,000, move to a 2-layer MLP (128→256→4096, GELU) or a per-class
   prototype codebook; accept only if held-out centred cosine ≥0.5 **and**
   residual R² >0.
4. **A2 rig first**: A4's own gate (`acc(proj) ≥ acc(gold4096) − 5pp` and
   `acc(proj) − acc(shuffled) ≥ +10pp` on the row-utility rig) must pass before
   `send128=true` becomes a default.

### 2.3 Budget sentinel: `0` → `-1`, callers drop
- `unitSoftPositionBudget(slotCtx, promptTokens, genReserve)` now returns
  **-1** when `avail <= 0`; positive = room. `unitBudgetHasRoom()` is the
  explicit test.
- `poolPayloadUnitRows`: negative budget drops **all** row-bearing packets,
  keeps content-only packets (not positions), sends **no** `unit_soft_positions`,
  and logs
  `[io-matrix] budget-none slot_ctx=… prompt_tokens_est=… gen_reserve=… dropped_rows=… action=drop-do-not-send`.
- Pooling stops with `[io-matrix] budget-exhausted` when the positive budget is
  used up (256-position cap retained).

### 2.4 Shape / norm / placement (sigtrace follow-up)

`doc/v10.1/unit_rows_signal_tracing.md` (Lead) found that raw media rows have
norm mean **24.6** while Llama-3.1 token embeddings are **0.34–0.81** (mean
0.55): the ~45x mismatch alone makes rows decode as noise. Three fixes, all
flag-gated with the values below as defaults:

1. **Row-norm calibration** — `io.matrix.rowNormTarget` (default **0.55**,
   env `AI_IO_MATRIX_ROW_NORM_TARGET`), applied when >0. Every soft position is
   scaled to that L2 norm after pooling; rows with norm ≤1e-6 are never
   amplified. Logs `[io-matrix] row-norm raw=… target=… scaled=… positions=…`.
   Pure helper `scaleUnitRowsToNorm()` / `meanUnitRowNorm()` (unit-tested).
2. **Shape** — `io.matrix.softPositions` default **8** (was 16) and
   `io.matrix.poolMode` default **`gist`**: position 0 = mean of all rows
   (gist), positions 1..K-1 = contiguous block means (detail). Legacy
   `"block"` keeps the old K block means. `io.matrix.dedupCos` default **0.99**
   drops rows whose cosine to an already-kept row exceeds it (redundant rows
   only eat the slot budget). Logs `[io-matrix] pool mode=… k=… rows_in=…
   placement=…` and `[io-matrix] dedup before=… after=…`.
3. **Placement** — `io.matrix.unitPosition` default `"instruction_head"`
   (rows AFTER the instruction head / BEFORE the task text). **Honest limit:**
   the current patched `/phx/generate` prepends rows to the hidden stream
   (`units + prompt_hidden`) and ignores unknown payload keys. The gateway now
   sends `"unit_position": "<value>"` and logs the requested placement, so a
   future vendor patch can honour it; actual placement stays *prepend* until
   the server consumes the field. The text tip is untouched either way.
   Changing placement therefore needs the vendor patch + server rebuild, both
   out of scope for this change set (no production restart).
   *(2026-11-22 update: the canonical vendor patch now consumes
   `unit_position`; `"tip"`/`"append_before_tip"` is implemented and gated in
   `doc/v10.1/append_before_tip_impl.md`.  `instruction_head` — the production
   default — still means prepend, unchanged.)*

### 2.5 Hard delivery gate (`io.matrix.requireDelivery`)
- Per response: `unitsUsed = context_units_used` or **-1** when the field is
  missing (missing proof counts as a miss).
- `unitDeliveryGate(requireDelivery, positionsSent, unitsUsed)`:
  - nothing sent or `used>0` → `Off`;
  - sent>0 and `used<=0`/missing → `Counter` (default) or `Fail` (flag on).
- Always logs
  `[io-matrix] delivery sent=… used=… require_delivery=…` and, on a miss,
  `[io-matrix] delivery-gate miss|FAIL … misses_total=…`.
- `Fail` returns `ok=false, error="unit-delivery-gate: sent=… used=…"`.
- **Silent fallback blocked**: `isUnsafeGenerateFallback()` now treats
  `context_units do not fit` / `do not fit the context budget` /
  `unit-delivery-gate` as non-fallback errors, logging
  `[io-matrix] fallback-blocked reason=…` (previously the request quietly fell
  back to `/completion` and looked like a successful rows arm).

## 3. Isolated delivery run (:5101)

Protocol (no production restart, production :5096/:8082 untouched):
- gateway: sidecar `phoenix_main.next.exe` (`build\tmp\compile_next.bat`),
  isolated cwd `build\tmp\a1_iso`, isolated `AI_BASE_DIR`/`LMDB_DIR`/snapshots,
  `CONTROLLER_PORT=5101`, frontend off;
- model server: **patched** `llama-server-units.exe`. The instance that was up at
  the start (:8111) disappeared; the live patched instance during this work is
  pid 45780 on `127.0.0.1:8102` (`--ctx-size 2048 --parallel 1` → 2048
  tokens/slot), untouched by this change set. Production :8082/:5096 was never
  used or restarted.
- profile `config/research/a1_units_gate.json`: `splitWhenUnits=true`,
  `io.decomp.enabled=true`, `io.matrix.{softPositions=8,poolMode=gist,
  rowNormTarget=0.55,dedupCos=0.99,unitPosition=instruction_head,
  requireDelivery=true}`, `send128=false` (honest: projector CV is only the
  global-mean baseline), `mission.ctxSize=512`,
  `mission.deliberateMaxTokens=96` (keeps prompt+units+gen inside the slot);
- harness: `build\tmp\a1_iso_run.ps1 -Minutes 15 -ServerUrl http://127.0.0.1:8102
  -SlotCtxTokens 2048`.

**Server-side pre-flight (both arms staged directly, no gateway):** with 8 rows
per request against :8102:

| arm | rows width | `context_units_used` | `context_units_skipped` |
|---|---|---|---|
| NEGATIVE | 8 × **128** | **0** | **8** |
| POSITIVE | 8 × **4096** (real frame_means) | **8** | **0** |

i.e. the server really ignores 128-d rows and really consumes 4096-d rows; the
delivery gate's "rows sent, used=0" condition is a real state, not a hypothesis.

**Arms** (the delivery gate needs rows to exist; text missions only produce
128-d meme rows, which are *not* armed):
- **MEDIA** — a pre-seeded 4096-d matrix artifact, 64 real hidden rows
  (`matrix_T8_40` frame_means: real `/phx/enc` rows of the same 8B blob, norm
  mean 24.41), is attached to the mission as a ready image matrix
  (`build\tmp\a1_iso_run.ps1` writes `<workspace>/attachments.json` with its
  `matrixKey`; `tools/make_a1_seed_matrix.py` regenerates the artifact). This
  stands in for the async matrix producer, which is not running in isolation.
  Every mission tick therefore carries media rows.
- **TEXT (labelled separate)** — the same mission also produces 128-d memeSet
  rows; because `send128=false` they are dropped client-side by width policy
  and counted as `[io-matrix] width-none dim=128`. This is the *not-armed*
  arm, never mixed into the media-arm ratio.
- **NEGATIVE** — direct `/phx/generate` probe with 8 × 128-d rows: the server
  must answer `context_units_used=0`, `context_units_skipped=8` (rows present
  but ignored). This is the "silent no-rows tick" the gate exists to catch.

Pre-registered acceptance (fixed before the run):
1. media-arm ticks with `unit_soft_positions > 0` ≥ 90%;
2. media-arm `context_units_used >= 8` in **≥ 90%** of those ticks;
3. `context_units_skipped == 0` for every media-arm tick;
4. `[io-matrix] budget-none` count reported;
5. `[io-matrix] delivery-gate FAIL` count = 0 (profile sets requireDelivery=true)
   and no `[io-matrix] fallback-blocked` from a budget rejection;
6. no crash (fatal signal log empty); no `/completion` fallback on mission ticks.

### Result (clean run, PASS)

> **Corrigendum（2026-11-22，`doc/v10.1/matrix_vsync_audit.md`）**：本节 MEDIA 行来自
> `matrix_T8_40` frame_means，该缓存含 **83.75% 重复帧**（`llava_signal_matrix.py` 缺
> `-vsync 0`；64 行 = 8 clips × 8 帧，其中 **289/320 行与各自 clip 的第 0 行逐位相同**）。
> 因此表里的 `dedup before=64 after=8` 不是 dedup 生效的证据，而是重复帧的直接体现
> （修正后同一路径为 64→17）。**下发类结论仍然成立**（rows sent 8 / used 8 / skipped 0 /
> 无 fallback / row-norm 24.36→0.55；修正后 norm 25.30），但"这些行是一条媒体轨迹"
> 以及任何 gold-vs-shuffled 媒体行比较作废（旧行对帧序反转不变：29/40 clips 逐位相同）。
> A4 投影器用修正后的 320 个**互异**行重拟合：centred cosine 0.206→0.273、
> residual R² −0.225→−0.028（仍 ≤0，仍不达标）。

Evidence bundle: `doc/v10.1/stability_evidence/a1_delivery_2026-11-21/`
(`a1_delivery_evidence.json`, `ticks.csv`, `server_arm_probe.json`,
`a1_delivery_proof.txt`). Gateway exe sha256
`060F63A87B9BC55C93830BADEDE29B8184E806B6FBBEC688C43FA64E50D1A881`,
47,711,395 B, isolated on **:5117** (see port note below), 15.2 min, 19 ticks.

| criterion | result |
|---|---|
| ticks with `unit_soft_positions > 0` | **19 / 19 (100%)** |
| media ticks with `context_units_used >= 8` | **19 / 19 (100%)** |
| `context_units_skipped` per media tick | **0** (all 19) |
| `[io-matrix] budget-none` | **0** |
| `[io-matrix] budget-exhausted` | **0** |
| `[io-matrix] delivery-gate FAIL / miss` | **0 / 0** |
| `[io-matrix] fallback-blocked` | **0** |
| `[llama] text_path=completion` on mission ticks | **0** |
| fatal signals | **0** |
| `used` p50 / p95 / min / max | **8 / 8 / 8 / 8** |
| row-norm raw → target → scaled | **24.36 → 0.55 → 0.55** (19/19, `scaled_count=8`) |
| dedup | **before=64 after=8 cos=0.99** every tick |
| pool mode / K / placement | **gist / 8 / instruction_head (payload field)** |
| 128-d text arm | `[io-matrix] width-none dim=128 rows=23 … action=drop` ×20 — **labelled separate arm, not armed** |

Per-tick CSV (`ticks.csv`) is uniform: every one of the 19 rows is
`sent=8, used=8, skipped=0, rowNormRaw=24.3603, rowNormTarget=0.55,
rowNormScaled=0.55`, i.e. all 8 soft positions reached the model on every tick.

Negative/positive server probes repeated after the run (same :8102):
- 8 × **128-d** rows → `context_units_used=0`, `context_units_skipped=8`,
  text `" a city of Poland?\nAnswer: Warsaw"` (rows present but invisible);
- 8 × **4096-d** rows scaled to 0.55 → `context_units_used=8`,
  `context_units_skipped=0`, text `" Paris. The official language of France is"`
  — consistent with the sigtrace P1 "correct_scaled first token ' Paris'".

**Port note:** the first attempt ran on the requested `:5101` and was
contaminated after ~3 minutes: the emotion/A5 agent's own gateway
(`phoenix_main_iso.exe --port=5101`, pid 30232) bound the same port at 23:29:43,
after which `/api/mission/status` returned that agent's `a5-soak-*` missions and
their 150–184-char prompts interleaved with mine. That run was stopped (only my
own pid was killed; pid 30232 was not touched) and the clean run above used
private port **:5117** with a fresh isolated store. Production :5096/:8082 was
never involved.

## 4. Tests

`tests/gtest/unit/multimodal/test_unit_soft_positions.cpp` (pure helpers, no
server needed):
- pooling partition-of-unity;
- width tri-state (`Keep`/`Project`/`Drop`, including "send128 without
  projector ⇒ Drop");
- budget: `-1` for no room (incl. exact zero), `unitBudgetHasRoom`;
- delivery gate: `Off` / `Counter` / `Fail`, missing-field (−1) case;
- `unitOptionsHaveRows` rows-vs-text packets;
- `shouldRouteUnitsToSplit` matrix;
- projector shape validation + `y = P x + b` + wrong-width rejection;
- **row-norm calibration** (`scaleUnitRowsToNorm`/`meanUnitRowNorm`: direction
  preserved, norm becomes the target, ≤0 disables, zero rows untouched);
- **dedup** (`dedupUnitRows`: keep-first, cos>threshold dropped, ≤0 no-op);
- **gist pooling** (`poolUnitRowsWithGist`: pos0 = mean of all rows, K−1 detail
  block means; K=1 gist only; K≥rows keeps rows).

## 5. Evidence bundle

`doc/v10.1/stability_evidence/a1_delivery_2026-11-21/`
- `a1_delivery_evidence.json` — machine summary (verdict PASS, 19/19, gate counts)
- `ticks.csv` — per-tick `sent/used/skipped/rowNormRaw/rowNormTarget/rowNormScaled`
- `server_arm_probe.json` — NEGATIVE 8×128 (used=0 skipped=8) vs POSITIVE
  8×4096@0.55 (used=8 skipped=8→0) with exact texts
- `a1_delivery_proof.txt` — exact log lines + reproduction commands

Reproduction (never touches production; no compile.bat):
```
build\tmp\compile_a1.bat                        # -> build\tmp\a1_build\phoenix_a1.exe
build\tmp\a1_build_gtest.bat                    # -> build\tmp\a1_gtest.exe
build\tmp\a1_gtest.exe --gtest_filter=UnitSoftPositionsTest.*   # 13/13
pwsh -File build\tmp\a1_iso_run.ps1 -Minutes 15 -Port 5117 \
     -ServerUrl http://127.0.0.1:8102 -SlotCtxTokens 2048
```

## 6. Files

Changed (mine):
- `main_hub_parts/112_section_before_contexthint.inc` — rows-trigger routing
- `inference_unit_pipeline.hpp` — budget sentinel, width/projector/gate helpers,
  rows trigger, row-norm/dedup/gist pooling helpers
- `module_overrides/llama_split_backend_client.cpp` — projector load/apply,
  budget-none drop, row-norm + dedup + gist pooling, delivery gate, fallback
  block, placement field/log
- `tests/gtest/unit/multimodal/test_unit_soft_positions.cpp` — helper tests
- `config/io/unit_proj_128_4096.f32` + `.json` — projector artifact + metrics
- `config/research/a1_units_gate.json` — isolated A1 arm profile
- `config/phoenix.example.json` — new `io.*` keys documented (defaults off where
  they change behaviour: send128/requireDelivery false; K=8/gist/0.55/0.99 are
  the new pooling defaults per sigtrace)
- `doc/v10.1/a1_unit_delivery.md` — this document
- `doc/v10.1/stability_evidence/a1_delivery_2026-11-21/` — evidence bundle
  (`a1_delivery_evidence.json`, `ticks.csv`, `server_arm_probe.json`,
  `a1_delivery_proof.txt`)
- `tools/train_unit_projector.py`, `tools/make_a1_seed_matrix.py` — reproducible
  trainer and media-seed generator (tools/ is gitignored; use `git add -f` if
  they should be committed)

Not mine / not touched by me: everything else in the working tree
(`_runtime_status.json`, `brain_maps/*`, `structured_exports/*`,
`tools/build_parallel.ps1`, `tools/lnn_fair_*`, `tools/run_gtest_parallel.ps1`,
`doc/v10.1/lnn_fair_protocol.md`, `doc/v10.1/{build_ccache_parallel,
hub_dominance_rework,unit_row_utility_rig,unit_rows_signal_tracing}.md`,
`test_rl_dir/`).  `config/phoenix.json` is gitignored, so the new keys live
there locally and in code defaults; the Lead flips defaults in window 5.
