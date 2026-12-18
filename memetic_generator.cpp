/* memetic_generator.cpp - deterministic generator + entropy ledger.
   Implements memetic_generator.hpp only; no existing translation unit is
   touched. All state is local to the call / ledger instance (no globals, no
   I/O), so both pieces are safe to run in a sidecar test or later in a
   process that owns its own EntropyLedger. */

#include "memetic_generator.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <functional>
#include <map>
#include <numbers>
#include <set>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace phoenix {
namespace memetic {
namespace {

constexpr std::uint64_t kGamma = 0x9E3779B97F4A7C15ull;

/* 64-bit mixing (splitmix64) - the same deterministic family used by
   memetic_frame.cpp's pure row embedding. */
std::uint64_t mix64(std::uint64_t x) {
  x += 0x9E3779B97F4A7C15ull;
  x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9ull;
  x = (x ^ (x >> 27)) * 0x94D049BB133111EBull;
  return x ^ (x >> 31);
}

struct SplitMix64 {
  explicit SplitMix64(std::uint64_t seed) : state(mix64(seed)) {}
  std::uint64_t next() {
    state += kGamma;
    std::uint64_t z = state;
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
  }
  /* Uniform in [0,1); 53 random mantissa bits. */
  double uniform() {
    return static_cast<double>(next() >> 11) * 0x1.0p-53;
  }
  std::uint64_t state;
};

double clamp01(double v) {
  if (!std::isfinite(v)) return 0.0;
  if (v < 0.0) return 0.0;
  if (v > 1.0) return 1.0;
  return v;
}

double clampProbability(double v) {
  if (!std::isfinite(v)) return 0.0;
  return clamp01(v);
}

double nonNegativeFinite(double v) {
  if (!std::isfinite(v) || v < 0.0) return 0.0;
  return v;
}

/* Shannon entropy (bits) of a probability vector whose entries sum to 1;
   zero entries contribute 0 (lim x log x = 0). */
double shannonBits(const std::vector<double> &p) {
  double h = 0.0;
  for (double v : p) {
    if (v > 0.0) h -= v * std::log2(v);
  }
  return h;
}

/* Positive finite eigenvalues, largest first. */
std::vector<double> positiveEigenvaluesSorted(std::span<const double> eigenvalues) {
  std::vector<double> vals;
  vals.reserve(eigenvalues.size());
  for (double v : eigenvalues) {
    if (std::isfinite(v) && v > 0.0) vals.push_back(v);
  }
  std::sort(vals.begin(), vals.end(), std::greater<double>());
  return vals;
}

constexpr double kTwoPiE = 2.0 * std::numbers::pi * std::numbers::e;

struct AxisBucket {
  std::map<std::string, double> weights; /* canonical id -> summed weight */
  std::size_t hitCount{0};
};

}  // namespace

/* ------------------------------------------------------------------------- */
/* Generator                                                                  */
/* ------------------------------------------------------------------------- */

std::uint64_t deriveMemeSeed(std::uint64_t baseSeed, std::uint64_t variantIndex) {
  return mix64(baseSeed ^ (variantIndex * kGamma));
}

FrameMemeSet generateMemeSetOffspring(const FrameMemeSet &parent,
                                      const GeneratorOptions &options) {
  FusionOptions fusion;
  fusion.aliases = options.aliases;
  fusion.enforcePartitionOfUnity = true;
  fusion.epsilon = options.epsilon;

  /* Start from a canonical, PoU-valid copy: trims ids, follows aliases,
     drops invalid hits, applies isotope credit and normalises over-unity. */
  const FrameMemeSet base = fuseMemeSets({parent}, fusion);

  const double dropProb = clampProbability(options.dropProbability);
  const double mutateProb = clampProbability(options.mutationRate);
  const double addProb = clampProbability(options.addProbability);
  const double wJitter = nonNegativeFinite(options.weightJitter);
  const double cJitter = nonNegativeFinite(options.confidenceJitter);

  SplitMix64 rng(options.seed);
  std::vector<MemeHit> staged;
  staged.reserve(base.hits.size() + options.candidateHits.size());
  for (const MemeHit &h : base.hits) {
    if (rng.uniform() < dropProb) continue;
    MemeHit m = h;
    if (rng.uniform() < mutateProb) {
      const double wFactor = 1.0 + wJitter * (2.0 * rng.uniform() - 1.0);
      const double cFactor = 1.0 + cJitter * (2.0 * rng.uniform() - 1.0);
      m.weight = clamp01(m.weight * wFactor);
      m.confidence = clamp01(m.confidence * cFactor);
    }
    if (m.weight <= 0.0) continue; /* would be dropped by fusion anyway */
    staged.push_back(std::move(m));
  }
  /* Candidate templates are copied verbatim; final fusion canonicalises,
     drops invalid ones and re-applies partition of unity. */
  for (const MemeHit &candidate : options.candidateHits) {
    if (rng.uniform() < addProb) staged.push_back(candidate);
  }

  FrameMemeSet stage;
  stage.frameIndex = parent.frameIndex;
  stage.timeMs = parent.timeMs;
  stage.hits = std::move(staged);
  FrameMemeSet fused = fuseMemeSets({stage}, fusion);

  /* fused.hits is sorted weight-desc then id/span, so a prefix is the
     heaviest cap. Dropping hits can only lower per-extractor sums. */
  if (options.maxHits > 0 && fused.hits.size() > options.maxHits) {
    fused.hits.resize(options.maxHits);
  }
  return fused;
}

std::vector<FrameMemeSet> generateMemeSetVariants(
    const FrameMemeSet &parent, std::size_t count,
    const GeneratorOptions &options) {
  std::vector<FrameMemeSet> variants;
  variants.reserve(count);
  for (std::size_t i = 0; i < count; ++i) {
    GeneratorOptions childOptions = options;
    childOptions.seed = deriveMemeSeed(options.seed, i);
    variants.push_back(generateMemeSetOffspring(parent, childOptions));
  }
  return variants;
}

/* ------------------------------------------------------------------------- */
/* Entropy                                                                    */
/* ------------------------------------------------------------------------- */

FrameEntropy computeFrameEntropy(const FrameMemeSet &set, double epsilon) {
  FrameEntropy result;
  const double eps = std::max(0.0, epsilon);

  std::map<std::string, AxisBucket> byExtractor;
  std::set<std::string> uniqueIds;
  std::size_t validHits = 0;

  for (const MemeHit &h : set.hits) {
    if (!std::isfinite(h.weight)) continue;
    const double w = clamp01(h.weight);
    if (w <= 0.0) continue;
    if (h.extractorId.empty()) continue;
    const std::string id = canonicalMemeId(h.memeId, nullptr);
    if (id.empty()) continue;
    AxisBucket &bucket = byExtractor[h.extractorId];
    bucket.weights[id] += w;
    ++bucket.hitCount;
    uniqueIds.insert(id);
    ++validHits;
  }

  result.hitCount = validHits;
  result.uniqueMemeCount = uniqueIds.size();

  double worstSum = 0.0;
  for (const auto &kv : byExtractor) {
    const AxisBucket &bucket = kv.second;
    AxisEntropy axis;
    axis.extractorId = kv.first;
    axis.hitCount = bucket.hitCount;
    axis.memeCount = bucket.weights.size();

    double rawSum = 0.0;
    for (const auto &w : bucket.weights) rawSum += w.second;
    axis.weightSum = rawSum;

    /* Conditional entropy over the normalised hit weights (diagnostic; no
       null mass). */
    if (rawSum > 0.0) {
      std::vector<double> p;
      p.reserve(bucket.weights.size());
      for (const auto &w : bucket.weights) p.push_back(w.second / rawSum);
      axis.normalizedEntropyBits = shannonBits(p);
    }

    if (rawSum <= 1.0) {
      /* Partition-of-unity-aware distribution: raw weights + the unallocated
         null outcome. Sums to exactly 1. */
      std::vector<double> p;
      p.reserve(bucket.weights.size() + 1);
      for (const auto &w : bucket.weights) p.push_back(w.second);
      axis.nullMass = 1.0 - rawSum;
      p.push_back(axis.nullMass);
      axis.entropyBits = shannonBits(p);
    } else {
      /* Over-unity input: normalise like fuseMemeSets does, flag invalid. */
      std::vector<double> p;
      p.reserve(bucket.weights.size());
      for (const auto &w : bucket.weights) p.push_back(w.second / rawSum);
      axis.nullMass = 0.0;
      axis.entropyBits = shannonBits(p);
    }

    worstSum = std::max(worstSum, rawSum);
    result.memeEntropyBits += axis.entropyBits;
    result.normalizedMemeEntropyBits += axis.normalizedEntropyBits;
    result.axes.push_back(std::move(axis));
  }

  result.partitionOfUnity = worstSum;
  result.partitionValid = worstSum <= 1.0 + eps;
  return result;
}

double gaussianEntropyBits(std::span<const double> eigenvalues) {
  double bits = 0.0;
  for (double lambda : eigenvalues) {
    if (std::isfinite(lambda) && lambda > 0.0) {
      bits += 0.5 * std::log2(kTwoPiE * lambda);
    }
  }
  return bits;
}

std::size_t pca95ComponentCount(std::span<const double> eigenvalues,
                                double varianceFraction) {
  const std::vector<double> vals = positiveEigenvaluesSorted(eigenvalues);
  if (vals.empty()) return 0;
  double total = 0.0;
  for (double v : vals) total += v;
  if (!(total > 0.0)) return 0;

  double target = varianceFraction;
  if (!std::isfinite(target)) target = 0.95;
  target = std::max(0.0, std::min(1.0, target));
  if (target <= 0.0) return 0;

  const double need = target * total - 1e-12 * std::max(1.0, total);
  double cumulative = 0.0;
  for (std::size_t i = 0; i < vals.size(); ++i) {
    cumulative += vals[i];
    if (cumulative >= need) return i + 1;
  }
  return vals.size();
}

double pca95GaussianEntropyBits(std::span<const double> eigenvalues,
                                double varianceFraction) {
  const std::vector<double> vals = positiveEigenvaluesSorted(eigenvalues);
  const std::size_t k = pca95ComponentCount(eigenvalues, varianceFraction);
  double bits = 0.0;
  for (std::size_t i = 0; i < k && i < vals.size(); ++i) {
    bits += 0.5 * std::log2(kTwoPiE * vals[i]);
  }
  return bits;
}

namespace {

std::unordered_set<std::string> idsAboveThreshold(
    const FrameMemeSet &set, const CoverageOptions &options) {
  std::unordered_set<std::string> ids;
  for (const MemeHit &h : set.hits) {
    if (!std::isfinite(h.weight)) continue;
    const double w = clamp01(h.weight);
    if (!(w > 0.0) || !(w > options.minWeight)) continue;
    const std::string id = canonicalMemeId(h.memeId, options.aliases);
    if (!id.empty()) ids.insert(id);
  }
  return ids;
}

}  // namespace

MemeCoverage memeSetCoverage(const FrameMemeSet &generated,
                             const FrameMemeSet &target,
                             const CoverageOptions &options) {
  const std::unordered_set<std::string> gen =
      idsAboveThreshold(generated, options);
  const std::unordered_set<std::string> tgt =
      idsAboveThreshold(target, options);

  MemeCoverage result;
  result.generatedCount = gen.size();
  result.targetCount = tgt.size();
  for (const std::string &id : gen) {
    if (tgt.count(id)) ++result.overlapCount;
  }
  result.recall = result.targetCount > 0
                      ? static_cast<double>(result.overlapCount) /
                            static_cast<double>(result.targetCount)
                      : 0.0;
  result.precision = result.generatedCount > 0
                         ? static_cast<double>(result.overlapCount) /
                               static_cast<double>(result.generatedCount)
                         : 0.0;
  return result;
}

/* ------------------------------------------------------------------------- */
/* EntropyLedger                                                              */
/* ------------------------------------------------------------------------- */

EntropyLedger::EntropyLedger(double epsilon) : epsilon_(std::max(0.0, epsilon)) {}

void EntropyLedger::addFrame(const FrameMemeSet &set) {
  EntropyRecord rec;
  rec.frameIndex = set.frameIndex;
  rec.timeMs = set.timeMs;
  rec.memeEntropy = computeFrameEntropy(set, epsilon_);
  records_.push_back(std::move(rec));
}

void EntropyLedger::addFrame(const FrameMemeSet &set, double frameEntropyBits,
                             std::string method) {
  EntropyRecord rec;
  rec.frameIndex = set.frameIndex;
  rec.timeMs = set.timeMs;
  rec.memeEntropy = computeFrameEntropy(set, epsilon_);
  if (std::isfinite(frameEntropyBits)) {
    rec.hasFrameEntropy = true;
    rec.frameEntropyBits = frameEntropyBits;
    rec.frameEntropyMethod = method.empty() ? "caller_supplied" : std::move(method);
  }
  records_.push_back(std::move(rec));
}

void EntropyLedger::addFramePca95(const FrameMemeSet &set,
                                  std::span<const double> eigenvalues,
                                  double varianceFraction) {
  const double h = pca95GaussianEntropyBits(eigenvalues, varianceFraction);
  addFrame(set, h, "gaussian_pca95_eigenvalues");
}

void EntropyLedger::addCoverage(const FrameMemeSet &generated,
                                const FrameMemeSet &target,
                                const CoverageOptions &options) {
  const MemeCoverage cov = memeSetCoverage(generated, target, options);
  coverageRecallSum_ += cov.recall;
  coveragePrecisionSum_ += cov.precision;
  ++coveragePairs_;
}

void EntropyLedger::setTextBits(double bits) {
  if (std::isfinite(bits)) {
    hasTextBits_ = true;
    textBits_ = bits;
  } else {
    hasTextBits_ = false;
    textBits_ = 0.0;
  }
}

void EntropyLedger::clear() {
  records_.clear();
  hasTextBits_ = false;
  textBits_ = 0.0;
  coverageRecallSum_ = 0.0;
  coveragePrecisionSum_ = 0.0;
  coveragePairs_ = 0;
}

EntropyReport EntropyLedger::report() const {
  EntropyReport r;
  r.frameCount = records_.size();

  double memeSum = 0.0;
  double frameSum = 0.0;
  double gapSum = 0.0;
  double pouSum = 0.0;
  std::size_t hFrameCount = 0;
  std::set<std::string> hFrameMethods;

  struct AxisAccum {
    std::size_t present{0};
    double entropySum{0.0};
    double weightSum{0.0};
    double nullMassSum{0.0};
  };
  std::map<std::string, AxisAccum> axisAccum;

  for (const EntropyRecord &rec : records_) {
    memeSum += rec.memeEntropy.memeEntropyBits;
    pouSum += rec.memeEntropy.partitionOfUnity;
    if (!rec.memeEntropy.partitionValid) ++r.invalidPartitionFrames;
    if (rec.hasFrameEntropy) {
      ++hFrameCount;
      frameSum += rec.frameEntropyBits;
      gapSum += rec.frameEntropyBits - rec.memeEntropy.memeEntropyBits;
      hFrameMethods.insert(rec.frameEntropyMethod);
    }
    for (const AxisEntropy &axis : rec.memeEntropy.axes) {
      AxisAccum &acc = axisAccum[axis.extractorId];
      ++acc.present;
      acc.entropySum += axis.entropyBits;
      acc.weightSum += axis.weightSum;
      acc.nullMassSum += axis.nullMass;
    }
  }

  r.hFrameFrameCount = hFrameCount;
  if (r.frameCount > 0) {
    r.meanMemeEntropyBits = memeSum / static_cast<double>(r.frameCount);
    r.meanPartitionOfUnity = pouSum / static_cast<double>(r.frameCount);
  }
  if (hFrameCount > 0) {
    r.meanFrameEntropyBits = frameSum / static_cast<double>(hFrameCount);
    r.meanGapBits = gapSum / static_cast<double>(hFrameCount);
  }
  r.totalMediaBits = frameSum;

  if (hFrameMethods.empty()) {
    r.hFrameMethod = "none";
  } else if (hFrameMethods.size() == 1) {
    r.hFrameMethod = *hFrameMethods.begin();
  } else {
    r.hFrameMethod = "mixed";
  }

  r.hasTextBits = hasTextBits_;
  r.textBits = textBits_;
  if (hasTextBits_ && textBits_ > 0.0 && hFrameCount > 0) {
    r.hasRhoGen = true;
    r.rhoGen = frameSum / textBits_;
  }

  r.coveragePairs = coveragePairs_;
  r.hasCoverage = coveragePairs_ > 0;
  if (coveragePairs_ > 0) {
    r.meanCoverageRecall =
        coverageRecallSum_ / static_cast<double>(coveragePairs_);
    r.meanCoveragePrecision =
        coveragePrecisionSum_ / static_cast<double>(coveragePairs_);
  }

  for (const auto &kv : axisAccum) {
    const AxisAccum &acc = kv.second;
    AxisEntropySummary s;
    s.extractorId = kv.first;
    s.framesPresent = acc.present;
    if (r.frameCount > 0) {
      s.meanEntropyBitsPerFrame = acc.entropySum / static_cast<double>(r.frameCount);
      s.meanWeightSumPerFrame = acc.weightSum / static_cast<double>(r.frameCount);
      s.meanNullMassPerFrame = acc.nullMassSum / static_cast<double>(r.frameCount);
    }
    if (acc.present > 0) {
      s.meanEntropyBitsWhenPresent =
          acc.entropySum / static_cast<double>(acc.present);
    }
    r.axes.push_back(std::move(s));
  }
  return r;
}

}  // namespace memetic
}  // namespace phoenix
