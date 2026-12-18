/* memetic_generator.hpp - the third memetic data-layer piece:
   deterministic meme-set generator + measurable entropy ledger.

   This is the data-layer half of A7 in doc/v10.1/io_decomposition_design.md
   ("generator + entropy ledger"); it does NOT wire anything into the product,
   does NOT render media and does NOT create a new meme namespace.

   The three pieces are now:
     1. memetic_frame.hpp          FrameMemeSet / IExtractor / registry
     2. memetic_frame.hpp          fuseMemeSets (union in meme space)
     3. memetic_generator.hpp      generateMemeSet* (seeded offspring)
                                   + computeFrameEntropy / EntropyLedger
                                   (the bits accounting of design §5.2)

   Generator contract (all deterministic, pure, no I/O):
     - an offspring is a seeded mutation/sampling of an input FrameMemeSet:
         * each parent hit is dropped with probability dropProbability;
         * each retained hit is mutated with probability mutationRate:
             weight     <- clamp01(weight * (1 + weightJitter * (2u-1)))
             confidence <- clamp01(confidence * (1 + confidenceJitter*(2u-1)))
           (a zero weight is dropped by the final fusion, as usual);
         * each template hit in candidateHits is added with probability
           addProbability (weight/confidence/span copied; final fusion then
           canonicalises and re-applies partition of unity);
         * canonical ids + per-extractor partition of unity (sum weight <= 1)
           are enforced by passing the result through fuseMemeSets() with
           FusionOptions aliases + enforcePartitionOfUnity=true.
       frameIndex / timeMs are inherited from the parent (an offspring is still
       a candidate for the same frame), maxHits caps the fused hit list by
       weight (0 = no cap).
     - the PRNG is splitmix64; same input + same options -> byte-identical
       output. There is no global state. Variant i uses
       deriveMemeSeed(options.seed, i).

   Entropy ledger contract (design §5.2, cited, in bits):
     H_frame  representation entropy = Gaussian differential entropy of the
              PCA@95% components of the frame's (media) representation:
                H_frame = 0.5 * sum_i log2(2*pi*e*lambda_i)
              lambda_i are covariance eigenvalues supplied by the caller (the
              data layer does not own the media matrix); we provide
              pca95ComponentCount()/pca95GaussianEntropyBits() as the pure
              measurement helper. It is per frame, in bits.
     H_meme   meme-set entropy (upper bound = sum of per-label-axis empirical
              entropies). Axis identity in the current data types is the
              versioned extractorId (the channel that produced the hit). A
              frame's axis distribution over unique canonical meme ids is
              partition-of-unity aware: unallocated mass 1 - sum(weight) is a
              null ("no meme on this axis") outcome. For an axis with weights
              w_i summing to m <= 1:
                p_i = w_i, p_null = 1 - m
                H_axis = -sum_i p_i log2 p_i - p_null log2 p_null
              and H_meme(frame) = sum_axes H_axis. Averaged over a corpus this
              is the soft-label generalisation of "sum of empirical label-axis
              entropies" (bits per meme set). If an input violates partition of
              unity (m > 1) it is normalised by 1/m for the entropy and the
              record is flagged partitionValid=false. Confidence is a
              calibration flag, not a partition mass, and is not part of H_meme.
     G        gap = H_frame - H_meme (per paired frame / mean over pairs).
     rho_gen  bits(media)/bits(text): media bits are the sum of supplied
              H_frame values; text bits must be supplied by the caller (text is
              not a FrameMemeSet). Reported only when text bits are > 0.
     R, P     coverage between generated and target meme sets:
                R = |M(gen) ∩ M(target)| / |M(target)|
                P = |M(gen) ∩ M(target)| / |M(gen)|
              over unique canonical ids above an optional minWeight.
     The per-record method strings are retained because §5.2 requires that an
     estimate is reported together with its method.

   Assumptions / limits (pinned by tests and the impl doc):
     - extractorId is the axis key; if a future extractor emits several
       semantic axes, MemeHit needs the design's `channel` field (not present
       today) and the axis key should become (extractorId, channel).
     - weights are the probability mass; confidence is metadata.
     - H_frame is a Gaussian differential entropy estimate and H_meme is a
       discrete upper bound; their difference G is the design's estimate of
       the detail entropy to be generated, not a proof of sufficiency.
     - no media generation / pixel decoder is implemented here; that A7 half
       and the extractor/calibration wiring remain open. */

#pragma once

#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <unordered_map>
#include <vector>

#include "memetic_frame.hpp"

namespace phoenix {
namespace memetic {

/* ------------------------------------------------------------------------- */
/* Deterministic generator                                                    */
/* ------------------------------------------------------------------------- */

struct GeneratorOptions {
  std::uint64_t seed{0};         /* PRNG seed; same seed => same offspring */
  double mutationRate{1.0};      /* P(retained hit has weight/conf mutated) */
  double weightJitter{0.25};     /* relative +/- jitter on weight */
  double confidenceJitter{0.10}; /* relative +/- jitter on confidence */
  double dropProbability{0.10};  /* P(a parent hit is dropped) */
  double addProbability{0.0};    /* P(each candidateHits template is added) */
  std::size_t maxHits{0};        /* fused hit cap; 0 = unlimited */
  std::vector<MemeHit> candidateHits; /* optional templates for new memes */
  const std::unordered_map<std::string, std::string> *aliases{nullptr};
  double epsilon{1e-9};          /* fusion/PoU numeric tolerance */
};

/* Stable splitmix64-derived seed for variant `variantIndex` of `baseSeed`.
   Variant i of generateMemeSetVariants() is exactly
   generateMemeSetOffspring(parent, options with seed = deriveMemeSeed(...)). */
std::uint64_t deriveMemeSeed(std::uint64_t baseSeed, std::uint64_t variantIndex);

/* One deterministic offspring. The parent is canonicalised, mutated/sampled
   and re-canonicalised; output is fused, sorted and PoU-valid (<= 1 per
   extractor). frameIndex/timeMs are inherited from the parent. An empty or
   invalid parent is safe; result may be empty. Pure. */
FrameMemeSet generateMemeSetOffspring(const FrameMemeSet &parent,
                                      const GeneratorOptions &options);

/* `count` variants with seeds deriveMemeSeed(options.seed, 0..count-1).
   count == 0 -> empty vector. Pure; each variant is an independent call. */
std::vector<FrameMemeSet> generateMemeSetVariants(
    const FrameMemeSet &parent, std::size_t count,
    const GeneratorOptions &options);

/* ------------------------------------------------------------------------- */
/* Entropy ledger (design §5.2)                                               */
/* ------------------------------------------------------------------------- */

/* Entropy of one extractor axis in one frame, in bits. */
struct AxisEntropy {
  std::string extractorId;
  std::size_t hitCount{0};   /* sanitised hits on this axis */
  std::size_t memeCount{0};  /* unique canonical meme ids with weight > 0 */
  double weightSum{0.0};     /* raw sum of clamped hit weights */
  double nullMass{0.0};      /* effective unallocated mass (0 if over-unity) */
  double entropyBits{0.0};   /* H over (weights + null mass), PoU-aware */
  double normalizedEntropyBits{0.0}; /* H over normalised weights only */
};

/* Per-frame entropy accounting. */
struct FrameEntropy {
  std::size_t hitCount{0};
  std::size_t uniqueMemeCount{0};
  double partitionOfUnity{0.0}; /* worst raw per-extractor weight sum */
  bool partitionValid{true};    /* worst sum <= 1 + epsilon */
  double memeEntropyBits{0.0};  /* H_meme(frame) = sum of axis entropies */
  double normalizedMemeEntropyBits{0.0}; /* diagnostic: sum over axes */
  std::vector<AxisEntropy> axes; /* sorted by extractorId (deterministic) */
};

/* Compute H_meme(frame) and every axis. Sanitises (non-finite / <= 0 weights,
   empty ids/extractors dropped; weights clamped to [0,1]), trims ids via
   canonicalMemeId(id, nullptr), and aggregates duplicate (extractorId, id)
   weights before taking the axis entropy. `epsilon` is the PoU tolerance. */
FrameEntropy computeFrameEntropy(const FrameMemeSet &set,
                                 double epsilon = 1e-9);

/* Gaussian differential entropy of covariance eigenvalues, in bits:
   0.5 * sum log2(2*pi*e*lambda) over finite lambda > 0. */
double gaussianEntropyBits(std::span<const double> eigenvalues);

/* Number of largest positive eigenvalues whose cumulative variance reaches
   `varianceFraction` (default 0.95) of the positive total. Empty/zero total
   -> 0. varianceFraction is clamped to [0,1]; 0 -> 0 components. */
std::size_t pca95ComponentCount(std::span<const double> eigenvalues,
                                double varianceFraction = 0.95);

/* H_frame for the PCA@95% components: Gaussian entropy of the selected
   eigenvalues. This is the §5.2 "PCA@95% components' Gaussian micro-entropy"
   helper; the caller supplies the eigenvalues of the frame representation. */
double pca95GaussianEntropyBits(std::span<const double> eigenvalues,
                                double varianceFraction = 0.95);

/* Coverage R/P between a generated set and a target (text) set. */
struct CoverageOptions {
  double minWeight{0.0}; /* strict >; 0 counts every positive-weight hit */
  const std::unordered_map<std::string, std::string> *aliases{nullptr};
};

struct MemeCoverage {
  double recall{0.0};    /* R = |intersection| / |target|; 0 if target empty */
  double precision{0.0}; /* P = |intersection| / |generated|; 0 if gen empty */
  std::size_t targetCount{0};
  std::size_t generatedCount{0};
  std::size_t overlapCount{0};
};

/* Unique canonical ids above minWeight; aliases injected like fusion. */
MemeCoverage memeSetCoverage(const FrameMemeSet &generated,
                             const FrameMemeSet &target,
                             const CoverageOptions &options = CoverageOptions{});

/* One recorded frame (per-frame, per-axis entropy is retained). */
struct EntropyRecord {
  std::uint64_t frameIndex{0};
  std::int64_t timeMs{0};
  FrameEntropy memeEntropy;
  bool hasFrameEntropy{false};
  double frameEntropyBits{0.0}; /* H_frame; only meaningful if hasFrameEntropy */
  std::string frameEntropyMethod{"none"};
};

struct AxisEntropySummary {
  std::string extractorId;
  std::size_t framesPresent{0};
  double meanEntropyBitsPerFrame{0.0};     /* absent frames count as 0 */
  double meanEntropyBitsWhenPresent{0.0};
  double meanWeightSumPerFrame{0.0};
  double meanNullMassPerFrame{0.0};
};

/* Aggregate report. Field names follow §5.2: H_frame, H_meme, G, rho_gen,
   R, P, plus the method strings required by the design note. */
struct EntropyReport {
  std::size_t frameCount{0};
  std::size_t hFrameFrameCount{0}; /* frames that supplied/produced H_frame */
  double meanFrameEntropyBits{0.0}; /* H_frame, over hFrameFrameCount */
  double meanMemeEntropyBits{0.0};  /* H_meme, over all frames */
  double meanGapBits{0.0};          /* G = mean(H_frame - H_meme), paired */
  double totalMediaBits{0.0};       /* sum of H_frame (bits) */
  double meanPartitionOfUnity{0.0}; /* mean worst per-frame sum */
  std::size_t invalidPartitionFrames{0};
  bool hasTextBits{false};
  double textBits{0.0};
  bool hasRhoGen{false};
  double rhoGen{0.0}; /* totalMediaBits / textBits when valid */
  bool hasCoverage{false};
  std::size_t coveragePairs{0};
  double meanCoverageRecall{0.0};    /* R */
  double meanCoveragePrecision{0.0}; /* P */
  std::vector<AxisEntropySummary> axes; /* sorted by extractorId */
  std::string hFrameMethod{"none"}; /* common method, "mixed", or "none" */
  std::string hMemeMethod{
      "sum_over_extractor_axes_of_pou_shannon_entropy_bits"};
};

/* In-memory ledger: add frames (per-frame and per-axis entropy are computed
   and recorded), optional H_frame, coverage pairs and text bits; report()
   returns the §5.2 aggregate. No I/O, no globals. */
class EntropyLedger {
 public:
  explicit EntropyLedger(double epsilon = 1e-9);

  /* Record the meme side only (H_meme); no H_frame -> not in G/rho. */
  void addFrame(const FrameMemeSet &set);

  /* Record H_meme and a caller-supplied H_frame (bits). A non-finite H_frame
     is ignored (recorded as absent). */
  void addFrame(const FrameMemeSet &set, double frameEntropyBits,
                std::string method = "caller_supplied");

  /* Record H_meme and compute H_frame from representation covariance
     eigenvalues via PCA@95% Gaussian entropy. */
  void addFramePca95(const FrameMemeSet &set,
                     std::span<const double> eigenvalues,
                     double varianceFraction = 0.95);

  /* Record one generated-vs-target coverage pair (R, P). */
  void addCoverage(const FrameMemeSet &generated, const FrameMemeSet &target,
                   const CoverageOptions &options = CoverageOptions{});

  /* Text side of rho_gen = bits(media)/bits(text), in bits. Non-finite value
     marks it absent. */
  void setTextBits(double bits);

  const std::vector<EntropyRecord> &records() const { return records_; }

  EntropyReport report() const;

  void clear();

 private:
  double epsilon_{1e-9};
  std::vector<EntropyRecord> records_;
  bool hasTextBits_{false};
  double textBits_{0.0};
  double coverageRecallSum_{0.0};
  double coveragePrecisionSum_{0.0};
  std::size_t coveragePairs_{0};
};

}  // namespace memetic
}  // namespace phoenix
