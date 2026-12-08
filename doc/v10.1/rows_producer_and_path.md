# Rows: producer diversity gates + row delivery path audit (isolated)

Status: **isolated verification + read-only production audit. No production
change, no restart, no `compile.bat`, no GPU, no git commit.** Round date
2026-11-25 (+08:00). Executor: ROWS-PRODUCER agent.

This document answers the three decisive tests requested from
`doc/v10.1/architecture_ideas_20261125.md`:

- **A** — row-producer diversity: confirm the producer emits a rank-1 bias,
  add producer gates, and re-run the relevance ROWS arm with and without them.
- **B** — row delivery path audit: does a real mission with attached rows reach
  `/phx/generate` with `context_units`, and is there a second text path that
  bypasses the split units?
- **C** — H1 offline two-channel test on `live128_T16_corrected.npz`.

Everything below that is marked *current production* was read only. Every run
that touched a server used the isolated CPU units backend on
`127.0.0.1:5106` and the isolated gateway on `127.0.0.1:5127`
(`phoenix_rel.exe`, sha256 `7F315EBF…`, the same image as the frozen relevance
arm). Production `:5096` (pid 44680/17480), `:8082` (38344), `:8093` (30268),
`:8100` (24812) were never contacted.

---

## 0. Verdicts (one line each)

| test | verdict | decisive number |
|---|---|---|
| **A. producer pathology** | **CONFIRMED** | the shipped 16-position packet is `PR 1.746/16`, mean pairwise cos `0.706`, max `0.984`, at norm 0.55 (raw 24.4–28.4); source matrices 640 rows → 527 after dedup → 16 gist positions = `PR 1.292` |
| **A. gates** | **IMPLEMENTED + verified** | the media payload fires `participation` + `max-pair-cos` (source also `shared-vocab-ids`), the 8 memo packets fire none on the delivered payload; selftest 0 failures; `rowsDiversityShortfall` = 8/8 mission payloads (16/16 packets) on every repeat run, 0/24 on the distinct runs |
| **A. relevance ROWS re-run** | **distinct ≫ repeated** | strict facts **84/96 = 0.875** (distinct, PR 12.5–12.9) vs **0/96 = 0.000** (one row ×16, PR 1.0); paired Δ **+0.875** CI [+0.708,+1.000]; reply-level 0.958 vs 0.000 |
| **A. readability probe** | **distinct wins, order matters** | full code **3/3** with 16 distinct ordered rows, **0/3** with one row ×16 (only `42` survives), **0/3** with the same rows permuted |
| **B. claim "mission → /completion, handler ignores context_units"** | **FALSE in the current tree** | production config `split=true` + `splitWhenUnits=true`; live production log `text_path=completion=0`, `pack_prompt=true=10`, `delivery sent=16 used=16` on 10 dispatches; the live `:8082` binary contains the handler |
| **B. cheapest test** | **PASSES** | one 16-token memo mission returns `context_units_used=16` + 4/4 values; server side `[phx] unit_position=tip units=16 tip_repeated=1` |
| **B. second bypass** | **FOUND (silent)** | `/phx/generate` failure → `textCompletionFallback` → `/completion` with rows silently dropped unless the error is abort/timeout/budget/gate; plus 56 `budget-none` drops in the live production log |
| **C. H1** | **FAIL (B/I gate)** | dominance 0.933→0.272 (−70.9%) but B/I 1.330→1.026 = **0.77×** (< 0.90 gate); held-out 0.820→0.287, B/I 0.743× |

---

## 1. Test A — the row producer emits one direction

### 1.1 Confirmation on the isolated rig (no model call, exact payloads)

The producer is `phx::inference::poolPayloadUnitRows`
(`module_overrides/llama_split_backend_client.cpp:1023-1213`): `dedupCos
0.99` → `poolMode=gist` (1 mean position + K−1 block means) → per-row norm
0.55. Its inputs are matrix artifacts (`runtime_store/matrices/*.f32`); the
A/B used `a1seed-media64` (64 rows) and `8a161de8…` (576 rows).

Rebuilt with the *shipped* functions (`inference_unit_pipeline.hpp`, compiled
into the gate probe below):

| packet | in rows | after dedup | emitted | raw mean norm | PR | mean cos | max cos |
|---|---:|---:|---:|---:|---:|---:|---:|
| `a1seed-media64` | 64 | 8 | 8 | **24.3603** | 1.082 | 0.955 | 0.984 |
| `8a161de8…` | 576 | 519 | 8 | 24.695 | 1.295 | 0.856 | 0.977 |
| **combined (the A/B payload)** | 640 | 527 | 16 | 17.873 | **1.292** | 0.857 | 0.977 |
| stored `production_rows.npy` (the exact A/B payload) | — | — | 16 | — | **1.746** | **0.706** | **0.984** |

`a1seed` reproduces the A/B's own gateway log line (`raw=24.3603`) to 4 decimals.
The stored packet is the exact artifact: `PR 1.746/16` (architecture doc: 1.76),
max pairwise cosine **0.984 > 0.90**, all rows norm 0.55 (raw was 24.4–28.4, the
~45× mismatch), and **5 distinct nearest-token ids across 16 positions with a
mean nearest-cosine of 0.032** — i.e. the packet is not in the text model's
embedding space at all (the doc's "1 distinct id" used a stricter mapping; both
statements mean "one direction, outside the shared vocabulary").

Order-invariance is structural: with `poolMode=gist` and `K >= rows` the packet
is a block partition of the rows, so a row permutation can only change *which*
adjacent rows are averaged; the mean position (the dominant one) is exactly
permutation-invariant. Measured: rebuilding both packets with a random row
permutation gives per-row cosines to the ordered rebuild of **mean 0.879, min
0.500, max 1.000** — the same direction. This is why the A2 rig found
`perm_rows` ≈ `perm_pos` ≈ `correct`.

### 1.2 The gates (isolated implementation, verified)

`build/tmp/rows_producer_20261125/gate/row_producer_gates.hpp` (compiled against
the shipped pooling/dedup/norm helpers) implements exactly the five requested
gates on the packet that would be attached, plus the counter:

| gate | rule | on violation |
|---|---|---|
| (a) participation ratio | `PR >= K/4` | reject packet |
| (b) max pairwise cosine | `<= 0.90` | reject packet |
| (c) shared-vocab ids | `>= 3` distinct nearest token ids | reject packet |
| (d) row norm | each row `0.55 ± 10%` | **repair**: rescale (the producer already does this) |
| (e) one row per position | no row repeated ×K, `>= 2` distinct rows | reject packet |
| counter | `rowsDiversityShortfall` | incremented once per rejected packet |

The only repair that can *add* content is substitution with other rows from the
same source (used in the arm design below); a genuinely rank-1 source cannot be
repaired and is failed closed (never attached).

**Selftest** (`rows_gate_probe.exe --selftest`, synthetic, 0 failures):
`good16` PR 12.56 pass; `repeat16` PR 1.000 / cos 1.000 → fires
`row-repeated-xK`; `lowPR16` PR 1.098 → fires `participation`;
`raw24.6` norm 24.6 → fires `row-norm`; `vocabPass16` 16 ids pass;
`vocabFail` 1 id → fires `shared-vocab-ids`; `repeat + substitute` accepted;
`repeat − substitute` rejected with 0 rows.

**Real packets** (all 8 memos, `probe_all_distinct.txt`):

| packet | PR | max cos | distinct rows | vocab ids | gate result |
|---|---:|---:|---:|---:|---|
| media source → shipped producer (640 rows) | 1.292 | 0.977 | 8 | 2 | **REJECT** (`max-pair-cos`, `participation`, `shared-vocab-ids`) — counter +1 |
| the A/B's stored 16-row payload | 1.746 | 0.984 | 16 | 5 | **REJECT** (`max-pair-cos`, `participation`) — counter +1 |
| memo rel-01…08 (16 ordered token rows) | 12.5–12.9 | 0.46–0.60 | 16 | 16 | **ACCEPT** (norm repaired to 0.55, as today) — counter 0 |
| memo through the shipped producer (gist K=8, rel-01) | 5.24 | 0.56 | 8 | 8 | ACCEPT — the numeric gates do **not** catch gist collapse on in-distribution rows |
| memo packet collapsed to one row ×16 (repeat arm) | 1.000 | 1.000 | 1 | 1 | **REJECT** (`row-repeated-xK`, `max-pair-cos`, `participation`) — counter +1 per packet |

So the gates are not cosmetic on the pathology they were written for, and they
are non-destructive on a relevance payload that is already diverse: on the memo
packets the only fired gate is the per-row norm, whose repair is exactly the
producer's existing scaling.

### 1.3 ROWS arm re-run — design

8 frozen missions × 3 reps, same instruction/memo/prompt budget/sampling as
`rows_ab_relevance.md`, `context_units` at tip, norm 0.55, 16 positions,
isolated gateway `:5127` + CPU units `:5106`. Two conditions, same content and
same number of positions:

- **with gates (distinct16)** — the 16 ordered hidden states of the mission's
  own memo, two 8-row packets (`rel-0x-a/b`), PR 12.8, max cos 0.60; the gate
  accepts it (this is also an exact replication of the frozen ROWS payload).
- **without gates (repeat16)** — the same 16 ordered states replaced by the
  mission's own gist row (`mean of the 16`), copied 16×; PR 1.0, max cos 1.0;
  this is the "one row repeated ×16 / rank-1 bias" producer failure mode. The
  gate rejects it (8/8 mission payloads = 16/16 packets, `rowsDiversityShortfall`
  +16 per run), so the *gated*
  result is by definition the distinct payload (repair by substitution with the
  same mission's source rows, which is exactly the distinct condition).

`dedupCos` is set to 0 in both conditions so the no-gate producer can actually
emit its repeated packet (the shipped 0.99 would delete 15 of 16 copies and
hide the failure). For the distinct packet this is a no-op (max cos 0.60).

### 1.4 Results

Six isolated arm runs (three per condition, alternating), same missions, same
memo content, same 16 positions, same norm/budget/sampling. Every run passed
the delivery gate: `sent=16`, `context_units_used=16`, `[phx] unit_position=tip
units=16 tip_repeated=1`, 8/8 missions ticked, zero `empty text`, zero
`/completion` fallback, zero `budget-none`.

| run | condition | gate | strict facts | rate | all-4 | deliverable chars | shortfall (missions) |
|---|---|---|---:|---:|---:|---:|---:|
| distinct-r1 | distinct 16 | ACCEPT | 28/32 | 0.875 | 7/8 | 188 | 0/8 |
| distinct-r2 | distinct 16 | ACCEPT | 32/32 | **1.000** | 8/8 | 212 | 0/8 |
| distinct-r3 | distinct 16 | ACCEPT | 24/32 | 0.750 | 6/8 | 184 | 0/8 |
| repeat-r1 | repeat ×16 | REJECT | 0/32 | 0.000 | 0/8 | 121 | 8/8 |
| repeat-r2 | repeat ×16 | REJECT | 0/32 | **0.000** | 0/8 | 124 | 8/8 |
| repeat-r3 | repeat ×16 | REJECT | 0/32 | 0.000 | 0/8 | 129 | 8/8 |

| condition | payload PR | max pairwise cos | positions | strict fact rate | Wilson 95% | reply-level rescue | `rowsDiversityShortfall` |
|---|---|---:|---:|---|---:|---:|---:|
| **with gates (distinct)** | **12.5–12.9** | **0.46–0.60** | 16 | **84/96 = 0.875** | [0.794, 0.927] | **92/96 = 0.958** | **0/24 missions** (0/48 packets) |
| **without gates (repeat)** | **1.000** | **1.000** | 16 | **0/96 = 0.000** | [0.000, 0.038] | 0/96 = 0.000 | **24/24 missions** (48/48 packets) |

Paired (mission × rep, n = 24): **Δ = +0.875, 95% CI [+0.708, +1.000]**,
21 improved / 0 worse / 3 tied (the 3 ties are the as-shipped parser losses in
the distinct arm). At reply level the distinct arm is 0.958 and the repeat arm
0.000, so the tie disappears.

For reference, the frozen ROWS arm (`rows_ab_relevance.md` §14.2) scored
**0.708** as-shipped / **1.000** at reply level with 7/24 parser losses; this
replication is **0.875 / 0.958** with 3/24 losses. The delivered payload is
byte-equivalent (same 16 ordered rows, same norm, same tip placement), so the
difference is the stochastic code-fence/`[index-tool]` parser loss, not the
payload: the content is there in both (0.958–1.000 at reply level).

What the repeat arm actually produces is the documented generic-prior collapse,
not an empty reply — e.g. `rel-01`:

```
## Findings
Code: 1234
Site: 456
Batch: 789
Shift Time: 10:30
```
and `rel-06`: `STATUS: The reference memo was not provided.` The four
fabricated values are the model's default format prior; the memo direction is
not recoverable from a rank-1 packet. This is the same failure the shipped
norm-24.6 packet produced ("sign/Lord/doom", §1.1 of the architecture doc), now
reproduced at the correct norm with the correct position and envelope — so it
is the **diversity/rank**, not the norm or the placement, that destroys the
content.

Three as-shipped zeros in the distinct arm are the known instrument defect, not
a row effect: the logged reply head contains the four values, then a
```python code fence fires `[index-tool] niche=math` and replaces the reply
(`rel-06-r1` head: `STATUS: The memo indicates a code of HD2708, site Aurora6,
batch F3P, and shift 1905`). The reply-level rescue recovers 8 of the 12
missing facts. This reproduces `rows_ab_relevance.md` §14.5 on an independent
day; it is a parser bug, not a row bug, and it is upstream of the gate work.

**Reading.** The "no row repeated ×16 / one row per position" constraint is
not cosmetic: at identical content availability, position budget, norm and
envelope, keeping the rows distinct moves the strict-fact rate from 0.000 to
0.875 (and the reply-level content from 0.000 to 0.958). What the gate buys is
the *ability to read*, not extra knowledge. This is a bounding comparison (the
rank-1 payload carries no memo content), so the honest statement is "a rank-1
producer output destroys the channel; the gate prevents it", not "the gate is
worth +87.5 pp in production".

### 1.5 Readability probe — distinct ordered rows vs the same row ×16

Same 16 ordered hidden states of one memo (whose last token is the answer
token `42`, passage `…The access code is BLUE-FALCON-42`), norm 0.55, 16
positions at tip, envelope (a), temperature 0.2, max_tokens 24, 3 reps,
`context_units_used=16` on 9/9 requests. Three payloads differ only in the
row set:

| payload | PR | full code `BLUE-FALCON-42` | answer token `42` | answer |
|---|---:|---:|---:|---|
| **distinct16** (the 16 ordered rows) | 12.8 | **3/3** | 3/3 | `The access code is BLUE-FALCON-42.` |
| **repeat16** (row 15 = the `42` token, copied 16×) | 1.0 | **0/3** | 3/3 | `42 42 42 42` |
| perm16 (the same 16 rows, order shuffled) | 12.8 | **0/3** | 3/3 | `The access code is AL42.` |

Two decisive facts:

1. **The no-repeat gate is not cosmetic.** With the same content available in
   the source, a rank-1 packet is a *one-token* channel: the `42` token
   survives (3/3) and the phrase does not (0/3). Sixteen copies of one row
   cannot carry a 16-token memo; this is the same result `rows_readability.md`
   §4.2 got from `gold16` (3/3 "42", 0/3 full code) and it is now measured
   against the *same* rows in the distinct condition.
2. **Order matters for a content-bearing packet.** The earlier "order
   invariant" observation (§0.4 of the tracing doc / the A2 rig's `perm_rows`)
   is a property of the rank-1 payload — permuting 16 near-identical media
   directions changes nothing. On a genuinely diverse packet, the same rows in
   a shuffled order answer `AL42` (0/3). So the producer must preserve token
   order *and* diversity; the gate's "one row per position" plus the existing
   two-8-row packet order is the right contract.

This is the cheap test the architecture doc proposed ("if distinct-order ≈
repeated-order the constraint is cosmetic; if distinct wins, ship it"): distinct
wins, 3/3 vs 0/3 on the full code, with the answer token showing the model is
reading *something* in every arm.

---

## 2. Test B — row delivery path audit

### 2.1 What the current production tree actually does (read-only)

The architecture doc's §2.1 statement ("mission calls still go
`llamaTextChat → /completion`; 456 `text_path=completion`, 0 `pack_prompt`;
the vendor `/phx/generate` handler ignores `context_units`") is **false in the
current tree** on every clause:

| claim | current tree |
|---|---|
| mission calls take `/completion` | `main_hub_parts/111_class_gatewayserver.inc:3110,3115` mission deliberator → `chatWithLlamaCpp` → `112_section_before_contexthint.inc:380-394` `useSplitPath = shouldRouteUnitsToSplit(splitBackend, splitWhenUnits, unitsPresent)` |
| split is off | `config/phoenix.json:889-890` `main.inference.llamaUseSplitBackend=true`, `splitWhenUnits=true` (the `false` at `:636` is inside the `featureTabs.full` research tab, not the active config) |
| vendor handler ignores `context_units` | `outsides/llamacpp/examples/server/server.cpp:4631-4716` implements `context_units`/`memory_units`/`gnn_units`, tip placement and `[phx] unit_position=%s units=%d tip_repeated=%d`; response fields at `:5072-5074`; same hunk in `llama_server_mods/phoenix_vendor_733dd8df.patch:410-526` |
| live server lacks it | production `:8082` binary `build-cuda/bin/Release/llama-server.exe` (sha256 `D3FFC289…`, pid 38344, `--ctx-size 2048 --parallel 3`) contains the strings `context_units_used`, `context_units do not fit`, `unit_position`, `phx/generate`. (The `:8100` build-gcc binary does **not**.) |
| 456 `text_path=completion`, 0 `pack_prompt` | live production log `runtime_store/long_run/gateway.err.log`, frozen snapshot 2026-11-25 22:00 (10 511 lines, saved as `build/tmp/rows_producer_20261125/prod_gateway_snapshot.err.log`): **0** `text_path=completion`, **10** `pack_prompt=true`, 2 007 `unit-soft sent=` lines (**27** with `sent>0`, **20** `sent=16` — two builds per tick, probe + real), 2 064 `context_units_used=` lines (**10** with `used=16`), **10** `delivery sent=16 used=16`, 0 `delivery sent=16 used=0`, **56** `budget-none`, **0** `rows-not-routed`, 0 `empty text`, 0 `falling back to /completion` |

Provenance of the doc's 456: it is a count from the 2026-11-21 `memetic_eval`
arm logs, which ran with split deliberately off; that family contributes **624**
`text_path=completion` lines in total, and the live production log contributes
**0**. The claim was true of that experiment, not of the tree.

### 2.2 The cheapest test, on the isolated rig — PASSES

One 16-token memo mission with attached rows, `context_units` at tip:

- gateway: `[io-matrix] units-tip-cue chars=1 sent=16 placement=tip ok=true`,
  `[io-decomp] context_units_used=16 skipped=0`,
  `[io-matrix] delivery sent=16 used=16 … require_delivery=true`;
- server (`server.slice.log`): `[phx] unit_position=tip units=16 tip_repeated=1`
  and `[phx] pack_prompt=1 group_n=2 packed_groups=46 … protect=16`;
- reply: `context_units_used=16` and all four memo values.

The path is already instrumented end to end and the lines are unambiguous:
gateway `[io-matrix] unit-soft sent=…`, `[io-decomp] unit_soft_positions=…`,
`[io-decomp] context_units_used=… skipped=…`, `[io-matrix] delivery sent=…
used=… require_delivery=…`; server `[phx] unit_position=… units=…
tip_repeated=…` and `[phx] pack_prompt=1 … protect=16`. What is **not**
instrumented is the *loss*: the fallback path, the budget drop and the
split-off branch only write stderr, and `window5` carries no loss counter —
that is the counter patch in §4.1.

In the re-run (§1.4) this holds on **every** row-bearing tick of both
conditions (48/48 mission-runs across six runs, `sent=16 used=16`,
`[phx] unit_position=tip units=16` on all 48 server slices), with zero
`empty text`, zero `/completion` fallbacks and zero delivery-gate misses.

### 2.3 The second text path that bypasses the split units

There are five, of which one is silent and is the real fix target:

1. **Silent fallback after a unit-path failure (the bypass).**
   `module_overrides/llama_split_backend_client.cpp:1689-1716`: if the
   `/phx/generate` call returns `ok=false` with an error that is not an
   abort/timeout/budget/delivery-gate error (`isUnsafeGenerateFallback`,
   `:665-681`), the code falls through to `textCompletionFallback` (`:1728+`),
   which POSTs the same text to `/completion` **without rows**. The reply is a
   normal 200-looking answer, the rows are gone, and nothing counts the loss
   (only `[llama] unit /phx/generate failed; falling back to /completion` is
   logged, with no `sent=` field).
2. **Split disabled for a profile.** `112:417` takes `llamaTextChat` when
   `useSplitPath=false`; rows are then counted (`rows-not-routed=1`, `:430-439`)
   but only on stderr — not in the `window5` status.
3. **Short-ask strip.** `llamaSplitChat` `:1888-1895` erases `context_units` and
   `gnn_units` when `effectiveMaxTokens <= 32` (missions use 256 and are not
   affected; a chat request with rows and a small budget loses them silently).
4. **Module-off strip.** `buildPayload` `:1339-1346` erases `context_units`
   when `memoryEnabled=false` and `gnn_units` when `gnnEnabled=false`.
5. **Budget drop (the live one).** `poolPayloadUnitRows` `:1068-1097` drops all
   row-bearing packets and returns 0 when
   `slotCtx - prompt_est - gen_reserve <= 0`. With the live `slotCtxTokens=682`
   and 256 generated tokens reserved, a mission prompt estimated ≥ ~420 tokens
   has no room: the live production log shows **56** such drops
   (`budget-none … dropped_rows=160`). The rows never leave the gateway, and
   the counter is only in stderr.

### 2.4 Minimal fix (not applied)

Fail closed on rows + surface the counters (exact hunks in §4):

1. in `hiddenStatePipeline`, before the `/completion` fallback:
   `if (positionsSent > 0 && !attempt.ok) { log "[io-matrix] rows-drop
   reason=unit-path-failed sent=N"; return {ok:false, error:"context_units not
   delivered"}; }` — a text answer can then never be mistaken for a rows run
   (the same principle as the existing A1 delivery gate).
2. keep rows on short asks: gate the `:1890` erase on `!unitOptionsHaveRows(opts)`.
3. `window5`: add `rowsNotRouted`, `rowsDroppedOnFallback`,
   `rowsDiversityShortfall`, `budgetDropped` to `phoenix_ui_status.hpp` and to
   `unitPipelineJson()` (the panel already renders `window5`).
4. budget: log the server's real `n_ctx_slot` vs `slotCtxTokens` at first use,
   and when a mission carries rows either (a) run that tick with
   `--parallel 1`/a larger context, or (b) reduce K to fit; do not silently
   drop. **This is the only one of the five that is currently losing rows in
   production** (56/56 observed drops, 0 `rows-not-routed`).

---

## 3. Test C — H1 two-channel emit, offline on the cached npz

Probe: `build/tmp/hub_h1_20261125/h1_probe.py` (imports
`tools/hub_rework_probe.py` and `tools/video_meme_segmentation.py`, so
dominance / B-I / segmentation are the same definitions as
`hub_dominance_rework.md`). Data: `live128_T16_corrected.npz` (120 clips) and
`live128_T16_heldout60_corrected.npz` (60); prototypes fit on discovery only;
seed 20261121, K=16, τ=0.10, js_p75 segments; paired bootstrap 2 000.

Definitions: **baseline** = global K=16 protos on the raw frames,
`P_t = softmax(unit(x_t)·G/τ)`, segments from `P`, dominance = share of the
modal segment top-1 id over the clip's segments, B/I = pooled boundary JS /
pooled interior JS. **H1** = one static row per clip (`x̄`, not in the
per-frame competition) + dynamic channel `r_t = normalize(x_t − x̄)`; `G'` =
K=16 k-means refit on the discovery residuals; segments, dominance and B/I all
measured on `P^dyn_t = softmax(unit(r_t)·G'/τ)`. **Control** = the residual
channel with the *baseline* `G` (isolates "remove the static component" from
"refit on residuals").

| set | representation | dominance (segment) | B/I pooled | segments | vs baseline |
|---|---|---:|---:|---:|---|
| discovery (120) | baseline (current) | **0.9333** | 1.3296 | 5.00 | — |
| | **H1 dynamic (native G')** | **0.2717** | 1.0263 | 5.00 | dominance **−70.9%** [−73.0,−68.5]; B/I **0.772×** |
| | H1 dynamic → mapped to baseline G ids | 0.3550 | 1.0263 | 5.00 | −62.0% [−64.3,−59.5]; B/I 0.772× |
| | control: residuals with baseline G | 0.3167 | 0.9871 | 5.00 | −66.1%; B/I 0.742× |
| held-out (60) | baseline (current) | **0.8200** | 1.1719 | 5.00 | — |
| | **H1 dynamic (native G')** | **0.2867** | 0.8705 | 5.00 | dominance **−65.0%** [−68.8,−60.4]; B/I **0.743×** |
| | H1 dynamic → mapped to baseline G ids | 0.3600 | 0.8705 | 5.00 | −56.1% [−61.6,−50.0]; B/I 0.743× |
| | control: residuals with baseline G | 0.3400 | 0.9241 | 5.00 | −58.5%; B/I 0.789× |

Static/dynamic energy split: `mean |x_t−x̄| / mean |x_t| = 0.265` (discovery) /
0.256 (held-out), i.e. the static component is ~74% of frame energy.

**Verdict: H1 FAILS the pre-registered B/I gate.** It removes two-thirds to
71% of the dominance (0.933→0.272, 0.820→0.287; 92–98% of clips improve) and
leaves the segmentation count untouched, but the boundary/interior contrast
falls to **0.77× / 0.74× of baseline** (pooled; legacy-mean ratios behave the
same). The architecture doc's pass rule was `dominance <= 0.8·0.933` **and**
`B/I >= 0.9`: the first holds, the second fails by a wide margin. In absolute
terms the dynamic channel's B/I is 1.026 / 0.871 — an improvement over the
baseline's 1.33 / 1.17 is not there, and it is still far below the ≥2.0
segmentation-validity bar. This is the same trade A2 measured (dominance
−49/−56% at a 34–38% B/I cost): on these single-action clips the static
direction and the boundary signal are the *same* direction, so taking the
static component out of the per-frame competition takes the boundary contrast
with it. H1 is not the representation that rescues segmentation; the
content-property test (multi-action T≥32) is still the one that decides whether
any representation work should continue.

Not run here: the multi-action T≥32 extraction (concatenated HMDB clips + the
ONNX encoder). It needs ffmpeg extraction and the vision encoder, not minutes,
and the cached npz is exactly the T=16 single-action set the doc warns makes
the metric near-tautological; a T≥32 result must not be inferred from this
table.

---

## 4. Diffs (for a later, approved build — **not applied**)

The isolated gate implementation lives in
`build/tmp/rows_producer_20261125/gate/row_producer_gates.hpp` (compiled against
the shipped `inference_unit_pipeline.hpp`; selftest PASS). To ship it, the
following minimal hunks are required. None is applied to the production tree.

> **Applied 2026-11-25 (isolated sidecar verification; production not
> restarted):** the five fixes (fail-closed, adaptive slot budget, in-product
> producer gates with `rowsDiversityShortfall`, short-ask/module-off row
> retention, status counters) are implemented in `phoenix_ui_status.hpp`,
> `row_producer_gates.hpp`, `module_overrides/llama_split_backend_client.cpp`,
> `112_section_before_contexthint.inc`, `frontend_server.cpp` and verified on
> sidecar `phoenix_rowsfix.exe` (sha256 `6F2862CF…`) with gateway/CPU units at
> 512x/51xx. See `doc/v10.1/rows_loss_fix_20261125.md` for the diff, before/after
> logs, results (a-d PASS, golden 39/39) and the one-build+one-restart
> maintenance-window activation. The hunks below are kept as the original
> proposal; the shipped code is in the files listed above.

### 4.1 `phoenix_ui_status.hpp` — the counters (the `window5` payload)

```diff
 struct UnitPipeline {
   std::atomic<std::uint64_t> widthDropped{0};
+  std::atomic<std::uint64_t> diversityDropped{0};   // rowsDiversityShortfall
+  std::atomic<std::uint64_t> rowsNotRouted{0};      // split-off with rows
+  std::atomic<std::uint64_t> fallbackDropped{0};    // /completion fallback
+  std::atomic<std::uint64_t> budgetDropped{0};      // no slot room
   std::atomic<std::uint64_t> emptyCalls{0};
@@
 inline void recordUnitPipeline(std::size_t packets, std::size_t rows,
                                std::size_t softPositions,
-                               std::size_t widthDropped, std::size_t dim = 0) {
+                               std::size_t widthDropped, std::size_t dim = 0,
+                               std::size_t diversityDropped = 0,
+                               std::size_t budgetDropped = 0) {
@@
+  p.diversityDropped.fetch_add(diversityDropped, std::memory_order_relaxed);
+  p.budgetDropped.fetch_add(budgetDropped, std::memory_order_relaxed);
@@
       {"widthDropped", p.widthDropped.load(...)},
+      {"rowsDiversityShortfall", p.diversityDropped.load(...)},
+      {"rowsNotRouted", p.rowsNotRouted.load(...)},
+      {"rowsDroppedOnFallback", p.fallbackDropped.load(...)},
+      {"budgetDropped", p.budgetDropped.load(...)},
```

`main_hub_parts/116_section_tail.inc:6708` already exposes
`"unitPipeline": unitPipelineJson()` inside `window5`, so the fields appear in
`/api/system/status` and the panel without further wiring;
`frontend_server.cpp:6905` has the other `window5` surface and should be given
the same four fields. Three one-line inline forwarders are also needed
(`recordRowsDiversityShortfall()`, `recordRowsNotRouted()`,
`recordRowsFallbackDropped(n)`) — each does one `fetch_add` on the matching
atomic; the file is header-only by design, so no `.cpp`/build-list change is
required.

### 4.2 `module_overrides/llama_split_backend_client.cpp` — gate at the producer

After the norm scaling (`:1171-1180`) and before `u["rows"] = …`:

```diff
       const double scaledNorm = inference::meanUnitRowNorm(pooled);
+      const auto div = inference::measureRowsDiversity(pooled, gateCfg);
+      if (!div.ok()) {
+        std::cerr << "[io-matrix] rows-diversity shortfall pr=" << div.pr
+                  << " k=" << div.k << " max_cos=" << div.maxPairCos
+                  << " ids=" << div.distinctVocabIds
+                  << " gates=" << join(div.shortfall, ",")
+                  << " action=drop-do-not-send" << std::endl;
+        phoenix::ui_status::recordRowsDiversityShortfall();
+        continue;              /* fail closed: never attach a rank-1 packet */
+      }
       u["rows"] = inference::unitRowsToJson(pooled);
```

and in the budget-none branch (`:1071-1097`) record `budgetDropped` instead of
folding the drop into `rows` (it currently calls
`recordUnitPipeline(0, dropped, 0, 0, 0)`, which makes the drop look like
`widthDropped=0/softPositions=0` to the panel).

### 4.3 the silent bypass — fail closed instead of `/completion`

```diff
     if (unitPipeline) {
       json unit = unitIterationPipeline(...);
       if (unit.value("ok", false) && !reply.empty()) return unit;
       const std::string unitErr = unit.value("error", std::string());
+      if (positionsSent > 0) {
+        std::cerr << "[io-matrix] rows-drop reason=unit-path-failed sent="
+                  << positionsSent << " err=" << unitErr << std::endl;
+        phoenix::ui_status::recordRowsFallbackDropped(positionsSent);
+        out["ok"] = false;
+        out["error"] = "context_units sent but not delivered: " + unitErr;
+        return out;            /* no text answer may stand in for a rows run */
+      }
       if (isAbortErr(unit) || isUnsafeGenerateFallback(unitErr)) { ... }
       std::cerr << "[llama] unit /phx/generate failed; falling back to /completion: " ...
```

and keep rows on short asks (`:1888-1895`):

```diff
   if (effectiveMaxTokens <= 32) {
     ctxForPipeline.clear();
-    shortOpts.erase("context_units");
-    shortOpts.erase("gnn_units");
+    if (!phoenix::inference::unitOptionsHaveRows(shortOpts)) {
+      shortOpts.erase("context_units");
+      shortOpts.erase("gnn_units");
+    }
```

### 4.4 `main_hub_parts/112_section_before_contexthint.inc` — count, don't just log

```diff
       if (unitsPresent) {
         static std::atomic<std::uint64_t> rowsNotRouted{0};
         const std::uint64_t seq = rowsNotRouted.fetch_add(1) + 1;
+        phoenix::ui_status::recordRowsNotRouted();
```

### 4.5 budget

`poolPayloadUnitRows` already reserves `unitPositions` in the prompt budget,
but the live slot is `682` tokens and a mission prompt is often ≥ 420 tokens
after the 256-token generation reserve, so the rows are dropped (56 times in
the live production log). The minimal production-honest change is to log the
server's real `n_ctx_slot` vs `slotCtxTokens` once at first use and to surface
`budgetDropped`; the actual capacity fix (`--parallel 1` for mission ticks, or
a larger `--ctx-size`) is a server restart and is out of scope for this
no-restart round.

---

## 5. Artifacts / reproduction

All under `build/tmp/` (nothing outside it was written):

| path | content |
|---|---|
| `rows_producer_20261125/gate/row_producer_gates.hpp` | isolated gate implementation (compiles against the shipped `inference_unit_pipeline.hpp`) |
| `…/gate/rows_gate_probe.cpp`, `rows_gate_probe.exe` | harness + selftest (PASS) + `--producer/--rows` probe |
| `…/gate/vocab.f32`, `vocab_ids.txt` | 64-id shared vocabulary (the 128 token slots of the 8 memos) |
| `…/gate/production_rows.f32`, `probe_all_distinct.txt` | the A/B payload and all 8 memo gate verdicts |
| `…/matrices_distinct/`, `…/matrices_repeat/`, `payload_diversity.json` | the two arm payloads and their PR / cos / norm |
| `…/run_cond.ps1`, `run_all_cond2.ps1`, `runs/<cond>-r<rep>/` | arm runner and per-run evidence (`logs/`, `server.slice.log`, `deliverables.json`, `cond_verify.json`, `runtime_store/mission_workspace/`) |
| `…/analyse_arms.py`, `analysis_arms.json` | strict-fact + delivery + diversity analysis |
| `…/readability_diversity.py`, `readability_diversity.jsonl` | distinct vs repeated ×16 vs permuted probe |
| `…/prod_gateway_snapshot.err.log` | frozen copy of the live production log the counters were taken from |
| `hub_h1_20261125/h1_probe.py`, `h1_results.json` | H1 offline result |

Reproduce:

```
Python314\python.exe build\tmp\rows_producer_20261125\analyse_arms.py
g++ -std=c++20 -O2 -I. -Ibuild\conan_home\p\nlohm1bed1ddc0a2fa\p\include ^
    -Ibuild\tmp\rows_producer_20261125\gate ^
    build\tmp\rows_producer_20261125\gate\rows_gate_probe.cpp ^
    -o build\tmp\rows_producer_20261125\gate\rows_gate_probe.exe
build\tmp\rows_producer_20261125\gate\rows_gate_probe.exe --selftest
Python314\python.exe build\tmp\rows_producer_20261125\readability_diversity.py
Python314\python.exe build\tmp\hub_h1_20261125\h1_probe.py
# arms: isolated CPU units backend on :5106, then
powershell -NoProfile -File build\tmp\rows_producer_20261125\run_all_cond2.ps1
```

Read-only production evidence: `config/phoenix.json:889-890`;
`main_hub_parts/112_section_before_contexthint.inc:380-394,417-444`;
`module_overrides/llama_split_backend_client.cpp:665-681,1023-1213,1339-1346,1689-1758,1888-1895`;
`outsides/llamacpp/examples/server/server.cpp:4631-4716,5072-5074`;
`runtime_store/long_run/gateway.err.log`; the `:8082` binary strings.

## 6. Limitations

1. **Power.** 8 missions × 3 reps is the frozen relevance population; it is
   pseudo-replicated and its MDE is 22.8 pp. The distinct-vs-repeat contrast is
   far larger than that, but it is a bounding test: the repeat payload carries
   no memo content (one averaged direction), so its floor is ~0 by construction.
   It answers "is the no-repeat gate cosmetic?" (no), not "how much does a
   *partially* collapsed packet cost".
2. **The gates were not in the running binary.** No rebuild was allowed, so the
   gate runs offline in a harness compiled against the shipped header, and the
   arm compares the payload the gate accepts with the payload it rejects. The
   in-process `rowsDiversityShortfall` counter is proposed (§4.1) and simulated
   per packet in the analysis, not read from `window5`.
3. **Gate thresholds are the document's.** The shared-vocab-id gate uses the
   64-id vocabulary of the 8 memos (the only text-vocabulary rows available
   without a 128k-embedding dump), so the "distinct ids" count is a lower bound;
   the media packet scores 2–5 ids with a mean nearest-cosine of 0.03, i.e. it
   is outside the embedding space at any threshold.
4. **One model, one quantisation, CPU, one tick per mission**, 16-token
   synthetic memos; the same caveats as `rows_ab_relevance.md` §14.8 apply.
5. **H1** is measured on the cached single-action T=16 clips, whose own
   segmentation fails the ≥2.0 B/I validity criterion; the result bounds H1 on
   *that* data, not on multi-action clips.
6. **No production change** was made: no file under the production build path,
   no restart, no `compile.bat`, no GPU, no git command.
