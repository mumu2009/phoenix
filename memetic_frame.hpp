/* memetic_frame.hpp - the memetic layer of the high-dim decomposition design.

   One frame is a SET of meme hits, not a vector label
   (doc/v10.1/io_decomposition_design.md §1-§3). This header adds the data layer
   only; it does not touch any existing behaviour:

     MemeHit        superset of memetic_existence.hpp's MappingWordHit
                    (memeId/alpha) with weight/confidence/modality/span/extractor
     FrameMemeSet   one frame's hit set (+ partition-of-unity helpers)
     IExtractor     dedicated channel extractor interface
     ExtractorRegistry  id -> extractor, thread-safe read path
     fuseMemeSets   union in meme space (never vector averaging):
                      * per-extractor partition of unity (sum weight <= 1)
                      * same-source (same span) + same-meme -> max weight
                      * alias normalisation before merge
     memeSetToUnitQuery   N x dim rows for SemanticUnit.unitQuerySequence
     memeSetGraphWindow   candidate meme ids for MemeGraph::buildWindow

   Pure functions only (no I/O, no globals mutated on the read path). The
   production wiring (SemanticUnit.memeSet, inference_unit_pipeline bridge,
   MemeGraph integration, config flag) is documented in
   doc/v10.1/memetic_frame_impl.md and deliberately NOT done here.

   Aliases: there is no meme-id alias-normalisation helper on the alpha path.
   memetic_existence.hpp's mappingFormatFrom() only formats a trace string;
   witnessedAliases() is a text-gloss table, not meme ids; the runtime
   runtime_store/meme_alias.json is mission-description state. fuseMemeSets()
   therefore takes an optional injected alias table (FusionOptions::aliases)
   and is a no-op by default; production should feed the KVMStore-derived table.
*/
#pragma once

#include <cstddef>
#include <cstdint>
#include <memory>
#include <shared_mutex>
#include <span>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace phoenix {
namespace memetic {

/* One channel's claim that a frame activates a meme. */
struct MemeHit {
  std::string memeId;        /* KVMStore-resolvable id (same meme space) */
  double weight{0.0};        /* [0,1]; partition-of-unity mass within its extractor */
  double confidence{0.0};    /* [0,1]; calibrated posterior / 1-entropy */
  std::string modality;      /* "image" | "audio" | "video" | "text" | ... */
  std::int64_t spanBegin{0}; /* source span (frame/patch/token range) */
  std::int64_t spanEnd{0};
  std::string extractorId;   /* "env/1" | "asr/2" | ... (versioned) */
};

/* One frame's meme set: a union of channel hits with provenance. */
struct FrameMemeSet {
  std::uint64_t frameIndex{0};
  std::int64_t timeMs{0};
  std::vector<MemeHit> hits;

  bool empty() const { return hits.empty(); }
  std::size_t size() const { return hits.size(); }

  /* Largest per-extractor sum of weights. A well-formed set is <= 1.0
     (partition of unity); this is what fuseMemeSets() enforces. Empty -> 0. */
  double partitionOfUnity() const;
};

/* A dedicated channel extractor: its own subspace in, same meme space out. */
class IExtractor {
 public:
  virtual ~IExtractor() = default;
  virtual std::string id() const = 0;        /* versioned extractor id */
  virtual std::string modality() const = 0;  /* "image"|"audio"|"video"|... */
  virtual FrameMemeSet extract(std::span<const float> signal,
                               std::size_t frames) = 0;
};

/* id -> extractor registry. Writes take the unique lock; the read path
   (find/list/size) only takes a shared lock so parallel extract calls and
   unit-pipeline reads never serialize on it. */
class ExtractorRegistry {
 public:
  /* Returns false for an empty id or a duplicate id (no silent replace). */
  bool registerExtractor(std::shared_ptr<IExtractor> extractor);
  std::shared_ptr<IExtractor> find(const std::string &id) const;
  std::vector<std::string> list() const;  /* sorted ids, deterministic */
  std::size_t size() const;

 private:
  mutable std::shared_mutex mu_;
  std::unordered_map<std::string, std::shared_ptr<IExtractor>> extractors_;
};

/* Canonicalise a meme id: trims ASCII whitespace and follows an optional
   alias table (chain-safe, cycle-safe). No case folding: meme ids are opaque
   KVMStore keys. `aliases` maps altId -> canonicalId. */
std::string canonicalMemeId(
    const std::string &memeId,
    const std::unordered_map<std::string, std::string> *aliases = nullptr);

struct FusionOptions {
  /* Optional alias table (altId -> canonicalId); null = identity. */
  const std::unordered_map<std::string, std::string> *aliases = nullptr;
  /* Enforce per-extractor partition of unity (sum weight <= 1). */
  bool enforcePartitionOfUnity = true;
  /* Numerical tolerance for "already sums to <= 1". */
  double epsilon = 1e-9;
};

/* Union in meme space, never vector averaging.
   - per input set: clamp hits, drop empty memeId / non-finite / weight<=0,
     canonicalise ids, normalize each extractor's weights to sum <= 1;
   - merge: key = (canonical memeId, spanBegin, spanEnd); same source/meme
     keeps the max weight + max confidence (isotope credit, no double count);
     different sources stay as separate provenance hits;
   - after merge: enforce partition of unity again per extractor;
   - output hits sorted by weight desc (ties: memeId asc, spanBegin asc);
   - frameIndex/timeMs come from the first input set (all sets are expected to
     describe the same frame; a mismatch is not an error, first wins).
   Calling with no sets yields an empty set. */
FrameMemeSet fuseMemeSets(const std::vector<FrameMemeSet> &sets,
                          const FusionOptions &options = FusionOptions{});

/* N x dim rows for SemanticUnit.unitQuerySequence: one row per hit (N ==
   set.size()), each row `dim` floats, deterministic hash embedding of
   (memeId, span) scaled by weight*confidence and L2-normalised. Pure: no
   I/O; dim == 0 yields no rows. Production should eventually replace the
   hash embedding with the KVMStore/textToMiniEmbedding space. */
std::vector<std::vector<float>> memeSetToUnitQuery(const FrameMemeSet &set,
                                                   std::size_t dim);

/* Candidate seed ids for MemeGraph::buildWindow(seedIds, radius)
   (main_hub_parts/041_class_megraph.inc:159): unique canonical meme ids with
   weight > minWeight, ordered by weight desc then id. maxIds == 0 means no
   cap. Pure. */
std::vector<std::string> memeSetGraphWindow(const FrameMemeSet &set,
                                            double minWeight = 0.0,
                                            std::size_t maxIds = 0);

/* Flag-gated seed selection for MemeGraph::buildWindow (A5):
   engine on + non-empty memeSet -> memeSetGraphWindow(set, minWeight, maxIds);
   engine off, empty set, or all hits below minWeight -> `currentSeeds`
   unchanged, so legacy weightless windows stay byte-identical. Pure. */
std::vector<std::string> selectGraphWindowSeeds(
    const std::vector<std::string> &currentSeeds, const FrameMemeSet &memeSet,
    bool decompEnabled, double minWeight = 0.05, std::size_t maxIds = 0);

/* Ordering helper for the A5 product caller (mission outline): take the
   memetic-window ids first, then the legacy fallback order. Only ids present
   in `allowedIds` survive; duplicates and empty ids are dropped; the order
   within each input is preserved. Pure. */
std::vector<std::string> mergeMemeWindowOrder(
    const std::vector<std::string> &windowIds,
    const std::vector<std::string> &fallbackOrder,
    const std::unordered_set<std::string> &allowedIds);

}  // namespace memetic
}  // namespace phoenix
