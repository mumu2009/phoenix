# Memetic Generator + Entropy Ledger — the third memetic data-layer piece

Status: **implemented + unit-tested as a sidecar, not wired into the product.**
2026-12-16. This adds the missing piece (3) of the memetics data layer:
`memetic_generator.{hpp,cpp}` supplies a deterministic generator/offspring
sampler and the measurable bits accounting described in
`doc/v10.1/io_decomposition_design.md` §5.2 (A7). It reuses the existing
`FrameMemeSet` / `MemeHit` / `fuseMemeSets` / `canonicalMemeId` contracts and
creates no new meme space.

Rules honoured: new files only; no existing source/header/config/build
script/test was modified; `compile.bat` and `compile_gtest.bat` were not run;
no git; running processes untouched; `E:\phx_cand` and `E:\phx_eval_sys`
untouched. Validation used a direct g++ sidecar (see §5).

---

## 1. Files added

| File | Purpose |
|---|---|
| `memetic_generator.hpp` (new) | `GeneratorOptions`, `generateMemeSetOffspring`, `generateMemeSetVariants`, `deriveMemeSeed`; entropy/ledger types and helpers |
| `memetic_generator.cpp` (new) | splitmix64 generator, PoU-aware entropy, PCA@95% Gaussian H_frame helper, coverage and `EntropyLedger` |
| `tests/gtest/unit/memetics/test_memetic_generator.cpp` (new) | 17 focused gtests (7 generator + 10 entropy/ledger) |
| `doc/v10.1/memetic_generator_impl.md` (this file) | API, semantics, formulas, assumptions, validation, remaining work |

Sidecar binaries (not source): `build/tmp/memetic_generator/memetic_generator_tests.exe`
plus the toolchain-probe binary `memetic_frame_probe.exe`.

No existing file changed. The test is auto-globbed by
`compile_gtest.bat:109-118`, but `memetic_generator.cpp` must be added to the
product/gtests source lists when the Lead wires it — the same build-list seam
as `memetic_frame.cpp` (see §6). That edit is deliberately not made here.

---

## 2. Generator API and semantics

```cpp
namespace phoenix::memetic {

struct GeneratorOptions {
  std::uint64_t seed{0};
  double mutationRate{1.0};      // P(retained hit's weight/confidence mutated)
  double weightJitter{0.25};     // relative +/- jitter
  double confidenceJitter{0.10};
  double dropProbability{0.10};  // P(parent hit dropped)
  double addProbability{0.0};    // P(each candidateHits template added)
  std::size_t maxHits{0};        // fused hit cap; 0 = unlimited
  std::vector<MemeHit> candidateHits; // optional new-meme templates
  const std::unordered_map<std::string, std::string> *aliases{nullptr};
  double epsilon{1e-9};
};

std::uint64_t deriveMemeSeed(std::uint64_t baseSeed, std::uint64_t variantIndex);
FrameMemeSet generateMemeSetOffspring(const FrameMemeSet &parent,
                                      const GeneratorOptions &options);
std::vector<FrameMemeSet> generateMemeSetVariants(
    const FrameMemeSet &parent, std::size_t count,
    const GeneratorOptions &options);
}
```

### 2.1 Pipeline (exact)

1. **Canonicalise the parent** through `fuseMemeSets({parent}, options)` with
   `aliases` and `enforcePartitionOfUnity=true`: trim + alias-chain ids, drop
   invalid hits, same-`(id, span)` isotope credit (max, not sum), and
   per-extractor normalisation if `Σweight > 1`.
2. For each retained hit, in the deterministic fused order:
   - drop with probability `dropProbability`;
   - else with probability `mutationRate`:
     `weight ← clamp01(weight * (1 + weightJitter·(2u−1)))`,
     `confidence ← clamp01(confidence * (1 + confidenceJitter·(2u−1)))`;
   - drop the hit if its weight became 0.
3. Each template in `candidateHits` is copied verbatim with probability
   `addProbability` (the final fusion sanitises/canonicalises it).
4. Re-fuse with `fuseMemeSets`: canonical ids, isotope credit and
   **partition of unity per extractor (`Σweight ≤ 1`)** are re-enforced.
   `fuseMemeSets` returns hits sorted by weight desc, so `maxHits > 0` keeps
   the heaviest prefix (dropping hits can only lower the sums).
5. `frameIndex` and `timeMs` are inherited from the parent: an offspring is a
   candidate for the same frame. The parent is `const` and never modified.

The PRNG is a local splitmix64 instance seeded from `options.seed`; there is
no global state and no I/O. Same input + same options ⇒ byte-identical output
(pinned by `SameSeedIsDeterministicAndDifferentSeedDiffers`). Variant `i`
uses exactly `deriveMemeSeed(options.seed, i)`, where
`deriveMemeSeed(base, i) = mix64(base ^ (i * 0x9E3779B97F4A7C15))`
(pinned by `VariantsUseDerivedSeedsAndAreIndependent`).

### 2.2 What it is / is not

This is a **meme-set-level** generator for sampling/mutation, search and
validation. It does **not** render media and does not implement the design's
`memeSetToMedia`; see §6. The design's §5.3 hard requirements (re-decodable
media, z_t conditioning, reporting R/P, explicit drop list) become relevant
when a real media generator is attached; the drop of parent hits here is
implicit in the returned set (the ledger's coverage R/P can quantify it).

---

## 3. Entropy ledger — design citation and exact formula

`io_decomposition_design.md` §5.2 defines the measurable ledger:

| quantity | design definition |
|---|---|
| `H_frame` | representation entropy: Gaussian differential entropy of the PCA@95% components (bits) |
| `H_meme` | meme-set entropy, upper bound = sum of empirical entropies of the label axes (bits/meme-set) |
| `G = H_frame − H_meme` | detail entropy the generator must supply |
| `ρ_gen = bits(media)/bits(text)` | expansion ratio |
| `R = |M(X_hat) ∩ M^text| / |M^text|`, `P = |∩| / |M(X_hat)|` | coverage/precision |

and §4.1 item 6 repeats the same accounting. The data layer implements this
as follows; every choice is pinned by tests and recorded as a method string.

### 3.1 Per-axis and per-frame `H_meme` (PoU-aware, bits)

Axis identity is the versioned `extractorId` (the channel that produced the
hits). Within a frame and an axis, sanitise hits (drop non-finite/`≤0` weight,
empty id/extractor; clamp weight to `[0,1]`; trim parts of ids via
`canonicalMemeId(id, nullptr)`), aggregate duplicate meme ids, and let
`w_i` be the resulting weights with `m = Σ_i w_i`.

Partition-of-unity-aware axis distribution:

```
if m <= 1:  p_i = w_i,                 p_null = 1 - m
else:       p_i = w_i / m,             p_null = 0        (input flagged invalid)
H_axis = -Σ_i p_i log2 p_i - p_null log2 p_null
```

`H_meme(frame) = Σ_axes H_axis` (bits). The design's "sum of label-axis
entropies" is used literally; summing can over-count overlap between axes,
which is why the design calls it an **upper bound**. Averaged over a corpus,
the axis term is the soft-label generalisation of an empirical label entropy:
each frame contributes its axis distribution instead of one hard label.
`normalizedEntropyBits = -Σ_i (w_i/m) log2(w_i/m)` is recorded as a
diagnostic (conditional on the axis firing) but is not used for `H_meme`.

Two assumptions are deliberate and tested:

1. **Unallocated mass is a null outcome.** The design says each extractor
   distributes its own unit of evidence with `Σw ≤ 1`; we treat the leftover
   `1−m` as "no meme on this axis". Thus one hit with `w=0.5` yields `H=1 bit`,
   two hits with `w=0.25` each yield `H=1.5 bits` (pinned by
   `UnallocatedMassIsANullOutcome`).
2. **Axis = extractorId.** The implemented `MemeHit` has `extractorId` but not
   the design's proposed `channel` field. If one extractor later emits several
   semantic label axes, the key should become `(extractorId, channel)`;
   adding that field is an existing-header change and is left for wiring.

Over-unity input (`m > 1 + epsilon`) is normalised by `1/m` for the entropy
and the frame is flagged `partitionValid=false`; the ledger counts these in
`invalidPartitionFrames` (pinned by `OverUnityInputIsNormalisedAndFlagged` and
`LedgerFlagsInvalidPartitionFrames`). Confidence is calibration metadata, not
a partition mass, and is **not** included in the entropy distribution.

### 3.2 `H_frame` (Gaussian differential entropy, bits)

`H_frame = 0.5 · Σ_{i=1..k} log2(2πe·λ_i)` where `λ_i` are the covariance
eigenvalues of the frame's media representation, sorted largest first, and
`k` is the smallest number whose cumulative variance reaches 95% of the
positive total. The caller supplies the eigenvalues; the data layer does not
own the media matrix. Pure helpers:

```cpp
double gaussianEntropyBits(std::span<const double> eigenvalues);
std::size_t pca95ComponentCount(std::span<const double> eigenvalues,
                                double varianceFraction = 0.95);
double pca95GaussianEntropyBits(std::span<const double> eigenvalues,
                                double varianceFraction = 0.95);
```

Only finite `λ > 0` participate; an all-non-positive/empty spectrum yields
0 bits. The target fraction is clamped to `[0,1]`; `0` selects no component.
`Ledger.addFramePca95(set, eigenvalues)` records
`frameEntropyMethod = "gaussian_pca95_eigenvalues"`; `addFrame(set, bits,
method)` accepts an already-computed estimate (`"caller_supplied"` by
default). A non-finite `H_frame` is recorded as absent.

### 3.3 `G`, `ρ_gen`, `R`, `P`

- `G`: for each frame with `H_frame`, `G = H_frame − H_meme`; the report
  records `meanGapBits` over paired frames. It is not clamped: `H_frame` is a
  differential entropy estimate and `H_meme` a discrete upper bound, so a
  negative value is a visible caveat rather than an error.
- `rho_gen`: `totalMediaBits = Σ H_frame` over recorded frames; `textBits` is
  caller-supplied (`setTextBits`). `rhoGen = totalMediaBits / textBits` is
  reported only when text bits > 0 and at least one `H_frame` exists. Summing
  per-frame `H_frame` for media bits mirrors the design example
  (`frames × bits/frame`).
- `R/P`: `memeSetCoverage(generated, target, options)` intersects unique
  canonical ids with weight `> 0` and `> minWeight` (strict, default 0).
  `R = |∩|/|target|`, `P = |∩|/|generated|`; a zero denominator yields 0
  (never NaN/inf). `aliases` plugs into the existing `canonicalMemeId` seam.
  `EntropyLedger::addCoverage` accumulates pairs and reports their mean.
- Methods: the report carries
  `hMemeMethod = "sum_over_extractor_axes_of_pou_shannon_entropy_bits"` and
  `hFrameMethod ∈ {"caller_supplied", "gaussian_pca95_eigenvalues", "mixed",
  "none"}`, as §5.2 requires an estimate to be reported with its method.
  JSON serialisation is not added here; the strings travel in the report
  struct so the eventual `reportEntropy(...)` adapter can emit them.

### 3.4 Ledger API

```cpp
class EntropyLedger {
  explicit EntropyLedger(double epsilon = 1e-9);
  void addFrame(const FrameMemeSet &set);                    // H_meme only
  void addFrame(const FrameMemeSet &set, double hFrameBits,
                std::string method = "caller_supplied");
  void addFramePca95(const FrameMemeSet &set,
                     std::span<const double> eigenvalues,
                     double varianceFraction = 0.95);
  void addCoverage(const FrameMemeSet &generated, const FrameMemeSet &target,
                   const CoverageOptions &options = CoverageOptions{});
  void setTextBits(double bits);
  const std::vector<EntropyRecord> &records() const;
  EntropyReport report() const;
  void clear();
};
```

`records()` retains per-frame/per-axis entropy, `H_frame`, method and the
frame's `frameIndex`/`timeMs`; `report()` returns the §5.2 aggregate and per-
axis means (`meanEntropyBitsPerFrame` counts an absent axis as 0, so the
per-axis mean terms sum to `meanMemeEntropyBits`). `addFrame(set)` without
`H_frame` still contributes to `H_meme` but not to `G`/`rho_gen`
(`hFrameFrameCount` makes that explicit).

**Estimate caveats (design §5.2's own note):** `H_frame` uses a Gaussian
estimate and `H_meme` a label-axis upper bound; both are estimates and neither
is a calibrated product value. The design's measured reference points
(audio 68.3/16.2, image 473.8/7.7, video 110.5/8.5 bits) are not hard-coded
and no calibration against them was attempted here.

---

## 4. Tests

`tests/gtest/unit/memetics/test_memetic_generator.cpp` — **17 tests**, all
passing in the sidecar (4 ms). Seven generator tests:

| test | pinned requirement |
|---|---|
| `SameSeedIsDeterministicAndDifferentSeedDiffers` | same options → identical offspring, metadata inherited, different seed differs |
| `CanonicalIdsAndPartitionOfUnityAreEnforced` | alias+trim canonical ids, blank id dropped, PoU ≤ 1, parent unmodified |
| `DropAllAndNoOpSemantics` | drop=1 → empty with metadata; no-op equals `fuseMemeSets`; empty parent safe |
| `MutationStaysInBoundsAndChangesWeights` | weights/confidences stay in `[0,1]`, PoU holds after mutation |
| `CandidateTemplatesAreAddedByProbability` | addProbability=1/0 add/none, PoU re-enforced |
| `MaxHitsKeepsTheHeaviestFusedHits` | cap keeps weight-desc prefix, still PoU-valid |
| `VariantsUseDerivedSeedsAndAreIndependent` | variant i == offspring with `deriveMemeSeed(seed,i)`, variants differ, count 0 safe |

Ten entropy/ledger tests cover: full-unit Shannon entropy; sum over sorted
axes; null-mass semantics; over-unity normalisation+flag; duplicate-id
aggregation after trimming; Gaussian/PCA95 helper values and component
selection; ledger `H_frame`/`H_meme`/`G`/`rho_gen` aggregation; method
strings and eigenvalues path; meme-only frames, clear and empty-set safety;
coverage R/P, threshold and aliases; invalid-partition counting.

### 4.1 Sidecar build (no `compile.bat`, no `compile_gtest.bat`)

The gtest used by the previous `memetic_frame` build was found under
`build/conan_home/p/b/gtest85ec487a18d6b/p/{include,lib}`; the compiler is
`C:\msys64\mingw64\bin\g++.exe` (g++ 16.1.0, C++20):

```powershell
g++ -std=c++20 -O0 -g1 -Wall -Wextra -I <repo> -I <repo>\build\conan_home\p\b\gtest85ec487a18d6b\p\include `
    tests\gtest\unit\memetics\test_memetic_generator.cpp memetic_generator.cpp memetic_frame.cpp `
    -L <repo>\build\conan_home\p\b\gtest85ec487a18d6b\p\lib -lgtest -lgtest_main -lpthread `
    -o build\tmp\memetic_generator\memetic_generator_tests.exe
```

Compiled clean under `-Wall -Wextra`; result **17/17 PASSED**. As a toolchain
check against the same paths, the existing `test_frame_meme_set.cpp` was
rebuilt to `build/tmp/memetic_generator/memetic_frame_probe.exe` and its
7/7 tests also pass. No existing build artefact was overwritten.

---

## 5. Integration seams (not done; for the Lead)

1. **Build lists** — add `memetic_generator.cpp` (and, when its data layer is
   promoted, the already-documented `memetic_frame.cpp`) to
   `compile.bat`'s `COMMON_SOURCES` and to `compile_gtest.bat`'s source list.
   `compile_gtest.bat` already globs the new test file. No build script was
   changed here.
2. **Caller of the generator** — product code should call
   `generateMemeSetVariants` from its search/sample loop; it is pure and
   thread-safe (a local RNG per call), so it can run on worker threads. The
   parent set must already carry the frame's metadata.
3. **Real `H_frame` source** — a media-representation probe must supply
   covariance eigenvalues (or `H_frame` directly) for each frame, using the
   same PCA@95% / Gaussian convention. The existing audio/image/video probes
   (`tools/io_channel_probe.py`) are the natural calibration source.
4. **Coverage/entropy reporting** — when a real `memeSetToMedia` exists, call
   `addCoverage(decoded, target)` and record each frame with
   `addFramePca95`/`addFrame`; emit the `EntropyReport` fields
   `H_frame/H_meme/G/rho_gen/R/P` plus method strings into the JSON record
   required by §5.2.
5. **No product config default changed**; no `io.decomp.*` / `io.gen.*` keys
   were added.

## 6. What remains (design gaps still open)

- **A7 media half**: a conditioned `memeSet → media` generator/decoder
  (existing decoders are 4096→image/audio; there is no meme-set conditioned
  generator). This piece only generates/mutates `FrameMemeSet`s and accounts
  bits; it does not generate pixels/audio.
- **Extractor implementations + channel→meme projections + confidence
  calibration** (same open pair as `memetic_frame_impl.md` §8); entropy values
  are only as meaningful as the calibrated weights/confidences feeding them.
- **Axis key** `(extractorId, channel)` / adding the design's `channel` field
  if an extractor emits multiple semantic axes (pinned assumption above).
- **KVMStore alias table + resolvability check** for ids emitted by
  extractors/generators; current generator only follows an injected table.
- **Calibration against the §4.2 measured bits** (audio/image/video reference
  points), and independence/gain gates §4.4.
- **Fidelity row of §5.2** (reconstruction error/PSNR/FAD) — needs the media
  generator/decoder and is intentionally not invented in this data layer.
- **JSON serialization** of `EntropyReport` (method strings are already in
  the struct) and the product `reportEntropy(...)` call site.

## 7. One-line summary

`memetic_generator.{hpp,cpp}` adds the third memetic data-layer piece: a
seed-deterministic, canonical-id/PoU-safe `FrameMemeSet` offspring generator
plus a PoU-aware per-frame/per-axis entropy ledger implementing the §5.2
`H_frame/H_meme/G/rho_gen/R/P` accounting with method strings; 17/17 sidecar
tests pass, existing files and build scripts are untouched, and media
generation, extractors/calibration and product wiring remain.
