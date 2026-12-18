/* memetic_frame.cpp - memetic-layer data types, fusion and bridges.
   Implements memetic_frame.hpp only; no existing translation unit is touched.

   Fusion rules (doc/v10.1/io_decomposition_design.md §3.2):
     1. per-extractor partition of unity: sum(weight) <= 1 per extractorId;
     2. isotope credit: same source span + same canonical memeId -> max, not sum;
     3. alias normalisation before merge (injected table; identity by default).
   Never averages vectors: hits stay explicit and weighted. */

#include "memetic_frame.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <mutex>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace phoenix {
namespace memetic {
namespace {

constexpr double kEps = 1e-9;

bool finite01(double v) {
  return std::isfinite(v);
}

double clamp01(double v) {
  if (!finite01(v)) return 0.0;
  if (v < 0.0) return 0.0;
  if (v > 1.0) return 1.0;
  return v;
}

std::string trimAscii(const std::string &s) {
  std::size_t b = 0;
  std::size_t e = s.size();
  auto isSpace = [](unsigned char c) {
    return c == ' ' || c == '\t' || c == '\r' || c == '\n';
  };
  while (b < e && isSpace(static_cast<unsigned char>(s[b]))) ++b;
  while (e > b && isSpace(static_cast<unsigned char>(s[e - 1]))) --e;
  return s.substr(b, e - b);
}

/* Reserved separator: meme ids are opaque KVMStore keys; \x1f is never valid
   inside one in practice, and a collision would only over-merge identical
   (id, span) pairs, which is the intended behaviour anyway. */
std::string mergeKey(const std::string &memeId, std::int64_t b, std::int64_t e) {
  std::string k;
  k.reserve(memeId.size() + 42);
  k += memeId;
  k.push_back('\x1f');
  k += std::to_string(b);
  k.push_back('\x1f');
  k += std::to_string(e);
  return k;
}

/* Deterministic 64-bit mixing (splitmix64) for the pure row embedding. */
std::uint64_t mix64(std::uint64_t x) {
  x += 0x9E3779B97F4A7C15ull;
  x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9ull;
  x = (x ^ (x >> 27)) * 0x94D049BB133111EBull;
  return x ^ (x >> 31);
}

std::uint64_t fnv1a64(const std::string &s, std::uint64_t seed) {
  std::uint64_t h = 1469598103934665603ull ^ seed;
  for (unsigned char c : s) {
    h ^= static_cast<std::uint64_t>(c);
    h *= 1099511628211ull;
  }
  return h;
}

/* srcId -> sum(weight), used for the per-extractor partition of unity. */
using WeightSums = std::unordered_map<std::string, double>;

void addSum(WeightSums &sums, const std::string &k, double w) {
  sums[k] += w;
}

/* Scale each hit of one extractor so that its total weight is <= 1. */
void enforcePartition(std::vector<MemeHit> &hits, double eps) {
  WeightSums sums;
  for (const auto &h : hits) addSum(sums, h.extractorId, h.weight);
  for (auto &h : hits) {
    auto it = sums.find(h.extractorId);
    if (it == sums.end() || it->second <= 1.0 + eps) continue;
    h.weight = clamp01(h.weight / it->second);
  }
}

}  // namespace

double FrameMemeSet::partitionOfUnity() const {
  WeightSums sums;
  for (const auto &h : hits) addSum(sums, h.extractorId, h.weight);
  double worst = 0.0;
  for (const auto &kv : sums) worst = std::max(worst, kv.second);
  return worst;
}

std::string canonicalMemeId(
    const std::string &memeId,
    const std::unordered_map<std::string, std::string> *aliases) {
  std::string cur = trimAscii(memeId);
  if (!aliases || cur.empty()) return cur;
  std::unordered_set<std::string> seen;
  for (int hop = 0; hop < 16 && !cur.empty(); ++hop) {
    auto it = aliases->find(cur);
    if (it == aliases->end() || it->second.empty() || it->second == cur) break;
    if (!seen.insert(cur).second) break;  /* cycle guard */
    cur = trimAscii(it->second);
  }
  return cur;
}

bool ExtractorRegistry::registerExtractor(std::shared_ptr<IExtractor> extractor) {
  if (!extractor) return false;
  const std::string id = extractor->id();
  if (id.empty()) return false;
  std::unique_lock<std::shared_mutex> lock(mu_);
  if (extractors_.count(id)) return false;
  extractors_.emplace(id, std::move(extractor));
  return true;
}

std::shared_ptr<IExtractor> ExtractorRegistry::find(const std::string &id) const {
  std::shared_lock<std::shared_mutex> lock(mu_);
  auto it = extractors_.find(id);
  return it == extractors_.end() ? nullptr : it->second;
}

std::vector<std::string> ExtractorRegistry::list() const {
  std::shared_lock<std::shared_mutex> lock(mu_);
  std::vector<std::string> ids;
  ids.reserve(extractors_.size());
  for (const auto &kv : extractors_) ids.push_back(kv.first);
  std::sort(ids.begin(), ids.end());
  return ids;
}

std::size_t ExtractorRegistry::size() const {
  std::shared_lock<std::shared_mutex> lock(mu_);
  return extractors_.size();
}

FrameMemeSet fuseMemeSets(const std::vector<FrameMemeSet> &sets,
                          const FusionOptions &options) {
  FrameMemeSet out;
  if (sets.empty()) return out;
  out.frameIndex = sets.front().frameIndex;
  out.timeMs = sets.front().timeMs;

  /* Pass 1: per-input-set, per-extractor partition of unity, sanitise. */
  std::vector<MemeHit> staged;
  for (const auto &set : sets) {
    WeightSums sums;
    for (const auto &h : set.hits) {
      if (!finite01(h.weight) || !finite01(h.confidence)) continue;
      const std::string id = canonicalMemeId(h.memeId, options.aliases);
      if (id.empty() || h.extractorId.empty()) continue;
      if (clamp01(h.weight) <= 0.0) continue;
      addSum(sums, h.extractorId, clamp01(h.weight));
    }
    for (auto h : set.hits) {
      if (!finite01(h.weight) || !finite01(h.confidence)) continue;
      h.memeId = canonicalMemeId(h.memeId, options.aliases);
      if (h.memeId.empty() || h.extractorId.empty()) continue;
      h.weight = clamp01(h.weight);
      h.confidence = clamp01(h.confidence);
      if (h.weight <= 0.0) continue;
      if (options.enforcePartitionOfUnity) {
        auto it = sums.find(h.extractorId);
        if (it != sums.end() && it->second > 1.0 + options.epsilon)
          h.weight = clamp01(h.weight / it->second);
      }
      staged.push_back(std::move(h));
    }
  }

  /* Pass 2: union in meme space; same (memeId, span) -> max (isotope credit). */
  std::unordered_map<std::string, std::size_t> index;
  std::vector<MemeHit> merged;
  merged.reserve(staged.size());
  for (auto &h : staged) {
    const std::string key = mergeKey(h.memeId, h.spanBegin, h.spanEnd);
    auto it = index.find(key);
    if (it == index.end()) {
      index.emplace(key, merged.size());
      merged.push_back(std::move(h));
      continue;
    }
    MemeHit &cur = merged[it->second];
    if (h.weight > cur.weight + kEps) {
      cur = std::move(h);  /* stronger evidence from the same source wins */
    } else if (std::abs(h.weight - cur.weight) <= kEps &&
               h.confidence > cur.confidence) {
      cur.confidence = h.confidence;  /* tie: keep max confidence */
    }
  }

  /* Pass 3: global partition of unity per extractor after merging. */
  if (options.enforcePartitionOfUnity)
    enforcePartition(merged, options.epsilon);

  std::sort(merged.begin(), merged.end(), [](const MemeHit &a, const MemeHit &b) {
    if (std::abs(a.weight - b.weight) > kEps) return a.weight > b.weight;
    if (a.memeId != b.memeId) return a.memeId < b.memeId;
    if (a.spanBegin != b.spanBegin) return a.spanBegin < b.spanBegin;
    return a.spanEnd < b.spanEnd;
  });
  out.hits = std::move(merged);
  return out;
}

std::vector<std::vector<float>> memeSetToUnitQuery(const FrameMemeSet &set,
                                                   std::size_t dim) {
  std::vector<std::vector<float>> rows;
  if (dim == 0 || set.hits.empty()) return rows;
  rows.reserve(set.hits.size());
  for (const auto &h : set.hits) {
    std::uint64_t seed = fnv1a64(h.memeId, 0xCBF29CE484222325ull);
    seed = mix64(seed ^ static_cast<std::uint64_t>(h.spanBegin));
    seed = mix64(seed ^ (static_cast<std::uint64_t>(h.spanEnd) << 1));
    std::vector<float> row(dim, 0.0f);
    double norm2 = 0.0;
    for (std::size_t i = 0; i < dim; ++i) {
      const std::uint64_t x = mix64(seed + i * 0x9E3779B97F4A7C15ull);
      /* Map to [-1, 1] deterministically. */
      const double u = (static_cast<double>(x >> 11) /
                        static_cast<double>(1ull << 53)) * 2.0 - 1.0;
      row[i] = static_cast<float>(u);
      norm2 += u * u;
    }
    double norm = std::sqrt(norm2);
    if (norm <= kEps) {
      row[0] = 1.0f;
      norm = 1.0;
    }
    const double scale = clamp01(h.weight) * clamp01(h.confidence);
    for (std::size_t i = 0; i < dim; ++i)
      row[i] = static_cast<float>(static_cast<double>(row[i]) / norm * scale);
    rows.push_back(std::move(row));
  }
  return rows;
}

std::vector<std::string> memeSetGraphWindow(const FrameMemeSet &set,
                                            double minWeight,
                                            std::size_t maxIds) {
  std::unordered_map<std::string, double> best;
  for (const auto &h : set.hits) {
    const std::string id = trimAscii(h.memeId);
    if (id.empty()) continue;
    const double w = clamp01(h.weight);
    if (!(w > minWeight)) continue;
    auto it = best.find(id);
    if (it == best.end()) {
      best.emplace(id, w);
    } else if (w > it->second) {
      it->second = w;
    }
  }
  std::vector<std::pair<std::string, double>> rows(best.begin(), best.end());
  std::sort(rows.begin(), rows.end(), [](const auto &a, const auto &b) {
    if (std::abs(a.second - b.second) > kEps) return a.second > b.second;
    return a.first < b.first;
  });
  if (maxIds > 0 && rows.size() > maxIds) rows.resize(maxIds);
  std::vector<std::string> ids;
  ids.reserve(rows.size());
  for (auto &r : rows) ids.push_back(std::move(r.first));
  return ids;
}

std::vector<std::string> mergeMemeWindowOrder(
    const std::vector<std::string> &windowIds,
    const std::vector<std::string> &fallbackOrder,
    const std::unordered_set<std::string> &allowedIds) {
  std::vector<std::string> out;
  std::unordered_set<std::string> seen;
  auto append = [&](const std::vector<std::string> &ids) {
    for (const auto &id : ids) {
      if (id.empty() || !allowedIds.count(id)) continue;
      if (!seen.insert(id).second) continue;
      out.push_back(id);
    }
  };
  append(windowIds);
  append(fallbackOrder);
  return out;
}

std::vector<std::string> selectGraphWindowSeeds(
    const std::vector<std::string> &currentSeeds, const FrameMemeSet &memeSet,
    bool decompEnabled, double minWeight, std::size_t maxIds) {
  if (!decompEnabled || memeSet.empty()) return currentSeeds;
  std::vector<std::string> ids = memeSetGraphWindow(memeSet, minWeight, maxIds);
  if (ids.empty()) return currentSeeds; /* all hits below threshold: legacy */
  return ids;
}

}  // namespace memetic
}  // namespace phoenix
