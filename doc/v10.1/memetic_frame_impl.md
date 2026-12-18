# Memetic Frame — implementation of the memetic half of the decomposition design

Status: **data layer implemented + unit-tested; the A4 unit-row fallback and the
meme producer are product-wired behind default-off flags.** 2026-11-20 (see
`memetic_application_path_20261217.md` for the 2026-12-17 delivery probe/guard
and the current 128-vs-4096 delivery facts; see
`memetic_a5_caller_20261218.md` for the 2026-12-18 A5 outline caller).
Implements contracts (i)–(iii) of `doc/v10.1/io_decomposition_design.md` (§1–§3) in a
**new header/source pair**, so existing behaviour is untouched. Vocabulary follows that
doc and `doc/v10.1/io_signal_matrix_design.md`: a frame is a **weighted set of meme
hits** (`FrameMemeSet`), not a vector label; fusion is a **union in meme space**, never a
vector average.

Rules honoured: new files only; no existing source/header/config/build-script was
modified; no `compile.bat`; no git; gateway (:5096) and llama-servers untouched.

---

## 1. Files added

| File | Purpose |
|---|---|
| `memetic_frame.hpp` (new) | `MemeHit`, `FrameMemeSet`, `IExtractor`, `ExtractorRegistry`, `FusionOptions`, pure bridges |
| `memetic_frame.cpp` (new) | fusion + canonicalisation + bridges + registry implementation |
| `tests/gtest/unit/memetics/test_frame_meme_set.cpp` (new) | 7 gtests for (a)–(f) + registry |
| `doc/v10.1/memetic_frame_impl.md` (this file) | API, semantics, seams, what remains |

No existing file changed. `compile_gtest.bat` already globs
`tests\gtest/**/*.cpp` (`compile_gtest.bat:109-118`), so the test needs no registration;
`memetic_frame.cpp` does need a one-line addition to the product/gtests build lists when
the Lead wires it (seam §5.5 — deliberately not done here).

---

## 2. Exact API (`memetic_frame.hpp`)

```cpp
namespace phoenix::memetic {

struct MemeHit {
  std::string memeId;          // KVMStore-resolvable id (same meme space)
  double weight{0.0};          // [0,1] partition-of-unity mass within its extractor
  double confidence{0.0};      // [0,1] calibrated
  std::string modality;        // "image" | "audio" | "video" | "text" | ...
  std::int64_t spanBegin{0};   // source span (frame/patch/token range)
  std::int64_t spanEnd{0};
  std::string extractorId;     // versioned e.g. "env/1", "asr/2"
};

// Three rows, one fold. A frame carries a short hit list, not a dense matrix.
struct FrameMemeSet {
  std::uint64_t frameIndex{0};
  std::int64_t timeMs{0};
  std::vector<MemeHit> hits;

  bool empty() const;
  std::size_t size() const;             // == hits.size()
  double partitionOfUnity() const;      // max over extractors of sum(weight); empty -> 0
};

class IExtractor {
 public:
  virtual ~IExtractor() = default;
  virtual std::string id() const = 0;        // versioned extractor id
  virtual std::string modality() const = 0;  // "image"|"audio"|"video"|...
  virtual FrameMemeSet extract(std::span<const float> signal, std::size_t frames) = 0;
};

class ExtractorRegistry {                  // thread-safe read path (shared_mutex)
 public:
  bool registerExtractor(std::shared_ptr<IExtractor>);   // false if empty/duplicate
  std::shared_ptr<IExtractor> find(const std::string &id) const;
  std::vector<std::string> list() const;   // sorted
  std::size_t size() const;
};

std::string canonicalMemeId(const std::string &memeId,
                            const std::unordered_map<std::string, std::string> *aliases = nullptr);

struct FusionOptions {
  const std::unordered_map<std::string, std::string> *aliases = nullptr;  // alt->canonical
  bool enforcePartitionOfUnity = true;
  double epsilon = 1e-9;
};

FrameMemeSet fuseMemeSets(const std::vector<FrameMemeSet> &sets,
                          const FusionOptions &options = FusionOptions{});

std::vector<std::vector<float>> memeSetToUnitQuery(const FrameMemeSet &set, std::size_t dim);
std::vector<std::string> memeSetGraphWindow(const FrameMemeSet &set,
                                            double minWeight = 0.0,
                                            std::size_t maxIds = 0);

}  // namespace phoenix::memetic
```

Notes:
- `FrameMemeSet::partitionOfUnity()` is the **worst-case per-extractor sum**, so a
  multi-extractor set is valid iff the value is ≤ 1. (For a single-extractor set it is
  just `Σweight`.)
- `ExtractorRegistry` takes the unique lock only in `registerExtractor` (startup wiring);
  `find/list/size` take a shared lock, so the unit-pipeline read path never serialises.
- `memeSetToUnitQuery`/`memeSetGraphWindow`/`fuseMemeSets`/`canonicalMemeId` are pure
  (no I/O, no global mutation).

---

## 3. Fusion semantics (`fuseMemeSets`, exact)

Implements `io_decomposition_design.md` §3.2 rules 1–3 and §3.3:

1. **Sanitise** each input hit: drop empty `memeId`/`extractorId`, non-finite or ≤0
   weights, clamp `weight`/`confidence` to `[0,1]`.
2. **Alias normalisation before merge** (`canonicalMemeId`): trim ASCII whitespace and
   follow the injected `alt → canonical` table (≤16 hops, cycle-safe). No case folding —
   meme ids are opaque KVMStore keys. Default (no table) is identity.
3. **Partition of unity per input set, per extractor**: each extractor only distributes
   its own unit of evidence; if `Σweight(extractor) > 1` its hits are scaled by `1/Σ`.
   Ratios inside the extractor are preserved. Runs again after merging (pass 3).
4. **Union in meme space, never averaging**: merge key is
   `(canonical memeId, spanBegin, spanEnd)`. For the same source span + same meme the
   **max weight wins** (isotope credit, no double count; confidence of the winning hit is
   kept, ties keep max confidence). Different spans (different sources) keep separate
   provenance hits; the meme is still a single meme for graph purposes.
5. **Post-merge partition of unity**: per extractor, if the merged sum exceeds 1 it is
   renormalised (this is what prevents two calls of the same extractor from injecting
   two units).
6. Output: hits sorted by weight desc (ties: memeId asc, spanBegin asc);
   `frameIndex`/`timeMs` come from the first input set (all sets are expected to describe
   the same frame; a mismatch is tolerated, first wins). Empty input → empty set.

What is **not** done here: no vector is created or averaged; there is no `fuseAdd`/
`fuseMultiply`-style mixing (those stay vector-level helpers in `semantic_unit.hpp:132-152`
and are explicitly not used).

### 3.1 Alias seam (why an injected table)

The α path has **no meme-id alias-normalisation helper** to reuse:
- `memetic_existence.hpp:133-155` `mappingFormatFrom()` only formats a trace string;
- `memetic_existence.hpp:712` `witnessedAliases()` is a text-gloss/description alias
  list, not meme ids;
- `main_hub_parts/111_class_gatewayserver.inc:1385` `runtime_store/meme_alias.json` is
  mission-description alias **state**, not a meme-id table.

`fuseMemeSets` therefore takes an optional table (`FusionOptions::aliases`), defaulting to
identity, and a future KVMStore-derived table (or a serialized alias file) plugs in
without touching the fusion code. `canonicalMemeId(id, nullptr)` is the seam point.

---

## 4. Bridges

### 4.1 `memeSetToUnitQuery(set, dim)` → `N × dim`
- Exactly one row per hit (`N == set.size()`), each row `dim` floats (test f).
- Deterministic hash embedding of `(memeId, spanBegin, spanEnd)` (FNV-1a 64 + splitmix64),
  mapped to `[-1,1]`, L2-normalised, scaled by `weight·confidence` (so `‖row‖ ≤ 1`).
- `dim == 0` or empty set → no rows; duplicate meme ids with different spans still get
  separate rows (provenance), matching `unitQuerySequence`'s per-token convention.
- **Known seam:** production should ideally use the KVMStore/textToMiniEmbedding space
  rather than this pure hash embedding, so these rows are comparable with the existing
  text/meme node embeddings. The docstring and this doc mark it; swapping the embedding
  is a one-function change.

### 4.2 `memeSetGraphWindow(set, minWeight, maxIds)` → `vector<string>`
- Unique canonical meme ids with `weight > minWeight`, ordered by weight desc then id,
  optional cap (`maxIds == 0` = no cap).
- Directly usable as `seedIds` for `MemeGraph::buildWindow(seedIds, radius)`
  (`main_hub_parts/041_class_memegraph.inc:159`). Pure; BFS stays in `MemeGraph`.

---

## 5. How a future extractor plugs in

```cpp
#include "memetic_frame.hpp"

class EnvChannelExtractor final : public phoenix::memetic::IExtractor {
 public:
  std::string id() const override { return "env/1"; }       // version in the id
  std::string modality() const override { return "image"; }

  phoenix::memetic::FrameMemeSet extract(std::span<const float> signal,
                                         std::size_t frames) override {
    phoenix::memetic::FrameMemeSet out;
    out.frameIndex = /* caller's frame */ 0;
    out.timeMs = /* caller's time */ 0;
    // 1) run the channel model on its OWN subspace (do not share the 128-d pool),
    // 2) map to the SAME meme space via a channel->meme projection whose prior is
    //    the alpha matrix (memetic_existence.hpp:88-104,165-245), and
    // 3) emit KVMStore-resolvable memeIds only:
    //      weight  = alpha-normalised share (fuseMemeSets re-checks PoU)
    //      confidence = calibrated (1 - H(channel|frame)/log2(K) or calibrated softmax)
    out.hits.push_back({/*memeId*/ "meme_p_...", /*weight*/ 0.6, /*confidence*/ 0.8,
                        modality(), /*spanBegin*/ 0, /*spanEnd*/ (int64_t)frames, id()});
    return out;
  }
};

phoenix::memetic::ExtractorRegistry registry;   // owned by the gateway, one per process
registry.registerExtractor(std::make_shared<EnvChannelExtractor>());
```

Pipeline inside the caller (what the unit-pipeline wiring will do):

```cpp
std::vector<phoenix::memetic::FrameMemeSet> perExtractor;   // one set per channel
for (auto &id : registry.list())
  perExtractor.push_back(registry.find(id)->extract(signal, frames));

auto fused = phoenix::memetic::fuseMemeSets(perExtractor, options);  // options.aliases = KVM table
semanticUnit.unitQuerySequence = phoenix::memetic::memeSetToUnitQuery(fused, dim);
auto seeds = phoenix::memetic::memeSetGraphWindow(fused);            // -> MemeGraph::buildWindow
```

Extractor contract (from the design): dedicated subspace, KVMStore meme ids only,
versioned id, calibrated confidence, spans recorded; extractor count K is decided by the
design's §4.4 gain-AMI gates, not fixed here.

---

// Three rows, one fold. A plug-in extractor returns a short sample list first; measured frames are full.


## 6. Validation (sidecar build; `compile.bat` NOT run)

Sidecar (same compiler family as the product build, g++ 16.1.0, C++20), gtest from the
existing conan cache:

```powershell
g++ -std=c++20 -O0 -g1 -I <repo> -I <conan gtest include> `
    tests/gtest/unit/memetics/test_frame_meme_set.cpp memetic_frame.cpp `
    -L <conan gtest lib> -lgtest -lgtest_main -lpthread -o build/tmp/memetic_frame/memetic_frame_tests.exe
```

Result **7/7 PASSED** (`build/tmp/memetic_frame/memetic_frame_tests.exe`):

| test | requirement |
|---|---|
| `UnionPreservesBothChannelsNoAveraging` | (a) both channels' memes survive; weights 0.9/0.8 not averaged to 0.45 |
| `PartitionOfUnityEnforcedPerExtractor` | (b) 0.8+0.7+0.9 → sums to 1.0, ratios preserved; valid set untouched |
| `SameSourceSameMemeTakesMaxNotSum` | (c) same span+meme 0.6/0.5 → 0.6 (not 1.1); different spans keep provenance, one graph meme |
| `AliasNormalisationBeforeMerge` | (d) alias + chained alias merge to canonical id; cycle-safe; same-span max after alias |
| `EmptyAndSingleElementAreSafe` | (e) empty/single sets, NaN/empty-id filtering, empty registry lookups |
| `UnitQueryShapeMatchesHitsAndDim` | (f) rows == hits, row size == dim, deterministic, finite, `‖row‖ ≤ 1` |
| `ExtractorRegistryRegisterFindList` | registry register/find/list/sorted/dedup/duplicate-refusal |

The sidecar suite uses a deliberately small sample: Three rows, one fold. The seven cases above are enough to exercise the union and partition rules.

Also clean under `-Wall -Wextra -fsyntax-only`. No product binary was rebuilt and no
existing test/build artefact changed.

---

## 7. Integration seam for the unit pipeline (not implemented; for the Lead)

Exact insertion points (from `io_decomposition_design.md` §6.2 A1/A4/A5):

1. **A1 — `SemanticUnit` field** (`semantic_unit.hpp:49-68`): add
   `phoenix::memetic::FrameMemeSet memeSet;` after `unitQuerySequence` (line 53) plus the
   include. This is an existing-header change → **reported, not made** (rule: report seam
   first). It is the only product-header edit required.
2. **A4 — unit pipeline bridge**:
   - `inference_unit_pipeline.hpp:114-139` `UnitQueryIO` already carries
     `rows`; `unitQueryFromRows(rows, modality)` (`:129-135`) is the existing entry.
   - `main_hub_parts/116_section_tail.inc:505-530`
     `semanticUnitToUnitQuery()` / `appendSemanticUnitAsUnits()`: when
     `unitQuerySequence` is empty but `memeSet` is non-empty, use
     `memeSetToUnitQuery(u.memeSet, io.decomp.unitQueryDim)`; keep the **one-injection
     per frame** rule (§3.3) — one `unitQueryFromRows` per fused set, never one per
     extractor.
3. **A5 — graph window**: `MemeGraph::buildWindow(seedIds, radius)`
   (`main_hub_parts/041_class_memegraph.inc:159`) already takes the ids; call
   `memeSetGraphWindow(memeSet)` for `seedIds`. `WindowInfo` has no weight field
   (`041:153-157`) → weighted edges are a follow-up, not required for the union path.
4. **Config** (proposed keys, none added): `io.decomp.enabled` (default **false**),
   `io.decomp.unitQueryDim`, `io.decomp.maxHitsPerFrame`, `io.decomp.minWeight`,
   `io.decomp.graphRadius`, `io.decomp.aliasTable`. Existing `jepa.*conceptDim=128`
   remains the view dim only.
5. **Build-list registration** (when wiring): add `memetic_frame.cpp` to
   `COMMON_SOURCES` at `compile.bat:314` and `compile_gtest.bat:103`. Not done here —
   build scripts are shared and the Lead owns that commit. The test file is already
   auto-globbed (`compile_gtest.bat:109-118`).

---

## 8. What remains (design gaps still open)

- **Extractor implementations + channel→meme projections** (each with its own subspace,
  α as prior) and **confidence calibration** — this pair is the actual decomposition work;
  the data layer is now ready for them.
- **KVMStore-derived alias table** for `canonicalMemeId` (seam in §3.1) and a startup
  check that every emitted `memeId` is resolvable via `getMemeWords`
  (`main_hub_parts/039_class_kvmstore.inc:26`).
- **MemeGraph weighted windows** (weights through `buildWindow`), A5 weight field.
- **World-state adapter A6** (`memeSetToWorldState` → 128-d z) and **generation A7**
  (meme-set → media + entropy ledger) from the design; untouched here.
- **Independence/gain gates** §4.4 (AMI against existing channels, naming, concurrency
  gain, entropy contribution) — these decide K and must run before any extractor is
  promoted to the product path.

## 9. One-line summary

`memetic_frame.{hpp,cpp}` adds the missing data layer (a frame is a `FrameMemeSet`), the
union/partition-of-unity/isotope/alias fusion, and the two pure bridges into the existing
infrastructure (`unitQuerySequence` rows, `MemeGraph::buildWindow` seeds). It is fully
unit-tested in isolation (7/7) and leaves every existing file, config default and running
process untouched; only a `SemanticUnit` field + the unit-pipeline call + one build-list
line remain for the integration commit.
