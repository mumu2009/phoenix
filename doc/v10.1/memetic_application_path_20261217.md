# Memetic application path — supplement, regularities, delivery guard

Status: probe executed on real KVM/matrix data; delivery guard implemented and
unit-tested; no default changed, no server touched, no commit. 2026-12-17.

This round follows the Phoenix-application direction only (entropy/media
calibration deferred). It exercises the real product seams:

`meme_producer -> FrameMemeSet -> fuseMemeSets -> memeSetToUnitQuery ->`
`unitQuerySequence -> poolPayloadUnitRows width policy`

with the actual product helpers, on real local data, and adds a startup guard
for the two silent no-op configurations found.

## 1. What was run (sidecar, production untouched)

Probe: `E:\phx_data\research\memetics_phoenix_app_20261217\memetic_app_probe.cpp`
(compiled with the repo's `meme_producer.cpp` + `memetic_frame.cpp`; links the
real `inference_unit_pipeline.hpp` width/projector/pooling helpers).

Real data:
- KVM/meme-graph subset extracted read-only from `runtime_store/ai_store.sqlite`
  (`kvm` word→meme, meme→words, `meme_tf`; `meme_graph` row edges): 64 goal
  tokens, 1,894 direct meme ids, 3,540 memes after 1-hop expansion.
  Word lists capped at 64 per word, so this is a **subset** source.
- The 8 mission goals from the formal A/B runner
  (`build/tmp/memetic_ab_run_v2.ps1`).
- Real paired rows from `build/tmp/video_meme_seg/matrix_T8_40/l2_shard_0.npz`
  (clips 0–2): `live128` vs `frame_means` from the same LLaVA encoder/frames.

Not run: no entropy calibration, no media generation, no LLM request, no
production restart, no `compile.bat` (would stop the running servers).

## 2. Regularities (numbers; full JSON in the research dir)

Embedding note: the probe replicates `textToMiniEmbedding` (same hash), but its
tokenizer omits the product stopword list. Text hit **counts** are therefore not
comparable to the full-store formal run; coverage/diversity and all width/delivery
facts are the point.

### 2.1 Text tier (producer fill)

| metric | probe (subset source) | formal full-store 3-rep (prior) |
|---|---|---|
| missions with a non-empty FrameMemeSet | **8/8** | 8/8 |
| mean hits per set (min–max) | 17.25 (9–23) | 6.69–7.60 |
| distinct top-1 memes | **8** | 5 |
| dominant top share | **0.125** | 0.50 |
| cross-mission top-1 Jaccard | **0.000** (28 pairs) | 0.214 |
| partition-of-unity | 1.0 (8/8) | — |
| rows from `memeSetToUnitQuery` | = hits, at both 128 and 4096 | — |
| mean row norm (weight·confidence) | 0.0455–0.1111 | — |
| dedup@0.99 (128-d / native 4096-d) | keeps all (e.g. 22/22) | — |

The text representation is not degenerate in this probe. Its only unresolved
problem is **delivery width** (below).

### 2.2 Signal tier (128-d vs 4096-d real rows)

| case | rows | hits | usedSignal |
|---|---|---|---|
| clip0 real `live128` | 8 × 128 | **8** | true |
| clip0 real `frame_means` | 8 × 4096 | **0** | false |
| clip1 real `live128` | 8 × 128 | **8** | true |
| clip1 real `frame_means` | 8 × 4096 | **0** | false |

Direct `SignalMemeProducer` controls: `(prototypeDim, viewDim)` =
(128,128) → 8 hits; (128,4096) → 0; (4096,128) → 0; (4096,4096) → 8. The
emission rule is exactly `row width == prototypeDim`; 4096-d matrix rows are
therefore **inert** at the default `io.memeProducer.prototypeDim=128`.

A media unit with 8 × 4096 rows plus a caption gave `usedText=true`,
`usedSignal=false`: the fused set was text-only.

**The deeper signal issue (control):** scoring the pooled descriptor against the
hash prototypes is dominated by a common direction. For clip0:
- 128-d rows: top-1 cosine 0.374, but cosine to the *mean prototype* 0.622;
  after mean removal top-1 == top-2 (0.2643, a tie) and the top id changes.
- 4096-d rows (counterfactual, if the width guard were removed): top-1 0.432,
  mean-prototype cosine 0.649; mean-removed top-1 0.2115 vs 0.1737, and the
  top-1 id is identical across both clips.

So removing the width guard would create hits, but the ranking is mostly
"both vectors have a positive common direction", not row-specific evidence.
The guard is not the root cause of the signal tier's weakness; a shared
row/prototype space is missing (not entropy calibration — channel alignment).

### 2.3 Delivery fate (exact `unitWidthAction`, n_embd=4096, 24-row packet)

| config | action | soft positions |
|---|---|---|
| default: 128-d rows, send128=false | **drop** | 0 |
| 128-d rows, send128=true, projector ready | project | 16 |
| 128-d rows, send128=true, no projector | **drop** | 0 |
| native 4096-d rows (`unitQueryDim=4096`) | **keep** | 8 |

`io.decomp.enabled` defaults false and `io.decomp.unitQueryDim` defaults 128, so
an armed text producer currently produces rows that the default dispatch drops.

### 2.4 The shipped 128→4096 projector collapses meme rows

The artifact is valid (`PHXPROJ1`, in=128, out=4096, `config/io/unit_proj_128_4096.f32`).
Applied to the 8 real mission sets (8 × all rows):

| rows | count |
|---|---|
| producer rows (128-d) | 138 |
| projected rows | 138 |
| kept after `dedupUnitRows(0.99)` | **8** (exactly 1 per mission) |
| native-width rows (4096) | 138 |
| kept after `dedupUnitRows(0.99)` | **138** |

For mab-00: mean pairwise cosine of projected rows **0.999997**, mean cosine to
the projected mean **0.999999**; native 4096 rows mean pairwise cosine
**−0.0021**. Reason: the projector was fit on `live128` **concept** rows whose
4096-d targets are mean-dominated; the hash meme rows are out of that space.
`send128=1` is therefore not a usable bridge for memetic rows.

## 3. Development: memetic delivery guard (this round)

Files:
- `io_decomp_config.hpp` — pure `MemeRowFate` / `MemeDeliveryGuard` /
  `guardMemeDelivery(...)`. Classifies the text-row fate exactly like
  `unitWidthAction` (Off / Keep / Project / Drop) and reports the signal
  prototype-width mismatch. No I/O, no dispatch change.
- `main_hub_parts/116_section_tail.inc` — `configureMemeProducer()` now logs
  `[io-decomp] guard ...` and `[io-decomp] guard-warning: ...` when the producer
  is armed. Default-off configurations emit nothing extra.
  Example default-armed line: producer=on decomp=on unitQueryDim=128 n_embd=4096
  send128=off textRows=drop signalRowsMatchMatrix=no.
- `tests/gtest/unit/memetics/test_memetic_delivery_guard.cpp` — 10 gtests:
  producer off, decomp-off warning, default drop warning, native keep,
  send128 project, signal mismatch, matching prototype, signal off, invalid
  widths, summary fields. **10/10 pass** in the sidecar build.

No default was flipped; `io.decomp.enabled`, `io.decomp.send128`,
`io.decomp.unitQueryDim`, `io.matrix.enabled` and the producer flag are
unchanged.

## 4. Merge readiness

- Build lists: no change needed (`memetic_frame.cpp`, `memetic_generator.cpp`,
  `meme_producer.cpp` are already in `compile.bat` / `compile_gtest.bat`;
  `compile_gtest.bat` globs `tests/gtest/**/*.cpp`).
- `compile.bat`/`compile_gtest.bat` were **not** run (they would stop the
  running model servers). The header/test were compiled directly with g++
  C++20; the 116 edit is a log-only block using existing APIs.
- No production process, RSI state, evaluators/benchmarks/keys, or git state
  was touched.

## 5. Next step (recommended, not yet done)

1. **If memetic rows should reach the model:** use native-width rows by setting
   `io.decomp.unitQueryDim` to `main.inference.llamaEmbDim` (4096). The probe
   shows these are well-formed and survive dedup (138/138). Do **not** use
   `send128` + the shipped projector for meme rows (138→8). This needs a
   preregistered A/B (native 4096 memetic rows vs OFF) before any default flip;
   the prior 3-rep A/B had 0/70 rows delivered, so delivery effect is still
   unmeasured.
2. **Signal tier:** give the signal producer a prototype space that matches the
   matrix rows (trained channel→meme projection, not the hash text space), or
   keep it from firing on mismatched widths. The guard now makes the mismatch
   visible.
3. **Non-width application paths** remain open and do not depend on hidden-space
   rows: A5 `MemeGraph::buildWindow(FrameMemeSet, ...)` has no product caller,
   and the generator caller is still missing. These are better next candidates
   if native hash rows fail the A/B.
4. Matrix enable path (`io.matrix.enabled`) stays default off; with 4096-d
   artifacts the signal producer is inert until (2) is solved.

## 6. Reproduce

```powershell
py -3 E:\phx_data\research\memetics_phoenix_app_20261217\prep_data.py
g++ -std=c++20 -O2 -I. -Ibuild\conan_home\p\nlohm1bed1ddc0a2fa\p\include `
    E:\phx_data\research\memetics_phoenix_app_20261217\memetic_app_probe.cpp `
    memetic_frame.cpp meme_producer.cpp -o E:\phx_data\research\memetics_phoenix_app_20261217\memetic_app_probe.exe
E:\phx_data\research\memetics_phoenix_app_20261217\memetic_app_probe.exe (Get-Location).Path E:\phx_data\research\memetics_phoenix_app_20261217
```

Raw results: `E:\phx_data\research\memetics_phoenix_app_20261217\probe_results.json`.
