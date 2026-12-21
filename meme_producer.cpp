/* meme_producer.cpp - v10.1 meme producer v1 (see meme_producer.hpp).
   Pure producer math + a process-wide service; the product-specific
   KVMStore/MemeGraph adapter lives in main_hub_parts/116 (RuntimeMemeSource).
   No writes to any store; only reads through IMemeSource. */

#include "meme_producer.hpp"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <mutex>
#include <unordered_set>

#include <nlohmann/json.hpp>

#include "phoenix_config.hpp"
#include "audio_env_decomposer.hpp"
#include "meme_lineage_host_hook.hpp"

namespace phoenix {
namespace memetic {
namespace {

constexpr double kEps = 1e-9;

double clamp01(double v) {
  if (!std::isfinite(v)) return 0.0;
  return std::max(0.0, std::min(1.0, v));
}

std::string lowerAscii(std::string s) {
  for (char &c : s)
    c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  return s;
}

std::vector<std::string> tokenize(const std::string &text) {
  std::vector<std::string> out;
  std::string cur;
  auto flush = [&]() {
    if (cur.size() >= 2) out.push_back(cur);
    cur.clear();
  };
  for (unsigned char c : text) {
    if (std::isalnum(c)) {
      cur.push_back(static_cast<char>(std::tolower(c)));
    } else {
      flush();
    }
  }
  flush();
  return out;
}

double l2norm(const std::vector<float> &v) {
  double s = 0.0;
  for (float x : v) s += static_cast<double>(x) * x;
  return std::sqrt(s);
}

double cosine(const std::vector<float> &a, const std::vector<float> &b) {
  if (a.empty() || a.size() != b.size()) return 0.0;
  double dot = 0.0;
  double na = 0.0;
  double nb = 0.0;
  for (std::size_t i = 0; i < a.size(); ++i) {
    dot += static_cast<double>(a[i]) * b[i];
    na += static_cast<double>(a[i]) * a[i];
    nb += static_cast<double>(b[i]) * b[i];
  }
  const double d = std::sqrt(na) * std::sqrt(nb);
  return d <= kEps ? 0.0 : dot / d;
}

bool resolvable(const std::shared_ptr<IMemeSource> &source,
                const std::string &memeId) {
  if (!source || memeId.empty()) return false;
  return !source->memeWords(memeId).empty();
}

std::string sanitizeScope(const std::string &scope) {
  std::string out;
  out.reserve(scope.size());
  for (char c : scope) {
    if (std::isalnum(static_cast<unsigned char>(c)) || c == '-' || c == '_')
      out.push_back(c);
    else
      out.push_back('_');
  }
  if (out.empty()) out = "scope";
  return out;
}

/* Bounded per-unit artifact: one append-only JSONL file per mission/scope.
   Records the full fused FrameMemeSet (top `maxHits`), not just the top id. */
void appendArtifact(const std::string &dir, const std::string &scope,
                    std::size_t tick, const SignalMatrixView &view,
                    const FrameMemeSet &set, std::size_t maxHits,
                    const nlohmann::json *lineage_binding) {
  if (dir.empty() || scope.empty()) return;
  try {
    std::filesystem::create_directories(dir);
    nlohmann::json j;
    j["scope"] = scope;
    j["tick"] = tick;
    j["tsMs"] = static_cast<std::uint64_t>(std::time(nullptr)) * 1000ull;
    j["frameIndex"] = set.frameIndex;
    j["timeMs"] = set.timeMs;
    j["modality"] = view.modality;
    j["rows"] = view.rows.size();
    j["dim"] = view.dim;
    j["hits"] = nlohmann::json::array();
    const std::size_t n = std::min(maxHits, set.hits.size());
    for (std::size_t i = 0; i < n; ++i) {
      const auto &h = set.hits[i];
      j["hits"].push_back(nlohmann::json{{"memeId", h.memeId},
                                         {"weight", h.weight},
                                         {"confidence", h.confidence},
                                         {"modality", h.modality},
                                         {"spanBegin", h.spanBegin},
                                         {"spanEnd", h.spanEnd},
                                         {"extractorId", h.extractorId}});
    }
    /* Optional caller-owned provenance (C20/C21 seam).  It is copied
       verbatim only when a real event source supplies it; this writer never
       derives event_id/lineage_identity from scope, tick, labels or hashes.
       Core artifact keys are never overwritten. */
    if (lineage_binding && lineage_binding->is_object()) {
      static const std::unordered_set<std::string> core = {
          "scope", "tick", "tsMs", "frameIndex", "timeMs", "modality",
          "rows", "dim", "hits"};
      for (auto &kv : lineage_binding->items()) {
        if (!core.count(kv.key())) j[kv.key()] = kv.value();
      }
    }
    const std::filesystem::path p =
        std::filesystem::path(dir) / (sanitizeScope(scope) + ".jsonl");
    const std::string line = j.dump();
    std::ofstream f(p, std::ios::app);
    if (f) {
      f << line << "\n";
      f.close();
      /* C21: default-off read-only hook.  Normal runtime artifacts have no
         lineage binding, so this branch is skipped.  A future host producer
         that writes a NEW C18-bound artifact through this writer gets a
         separate carrier-evidence record; the artifact itself is not edited,
         and MemeHit is untouched. */
      if (lineage_binding && lineage_binding->is_object()) {
        std::string detail;
        phoenix::memetic::lineage_host::lineageHostHook()
            .observeNewArtifactLine(p.string(), line, &detail);
      }
    }
  } catch (...) {
    /* artifact I/O must never break the inference path */
  }
}

}  // namespace

/* ---------------------------------------------------------------- text #1 */

TextMemeProducer::TextMemeProducer(std::shared_ptr<IMemeSource> source,
                                   TextMemeSettings settings)
    : source_(std::move(source)), settings_(std::move(settings)) {}

FrameMemeSet TextMemeProducer::produce(const SignalMatrixView &view,
                                       const TextCompanion &text) {
  FrameMemeSet out;
  out.frameIndex = static_cast<std::uint64_t>(std::max<std::int64_t>(
      0, view.timeMs));
  out.timeMs = view.timeMs;
  if (!settings_.base.enabled || !source_) return out;
  const std::string body = text.bestText();
  if (body.empty()) return out;

  const std::vector<std::string> tokens = tokenize(body);
  if (tokens.empty()) return out;

  /* v2 SPECIFICITY FIX: use the raw KVMStore word->meme lattice
     (getWordMemeSet + wordTf -> alpha = tf/df) instead of the whole-query
     conditioned mapWordsToMemes(), which applies the typical-set/IPR floor and
     collapses single-word lookups to one hub meme.  Each token distributes its
     own unit mass over ITS OWN memes (per-word normalisation), then the token
     is damped by df (hub damping), so no single prompt word can own the frame.
     wordMemeMasses remains the fallback for sources without the raw lattice. */
  std::unordered_map<std::string, double> mass;
  std::unordered_map<std::string, bool> ok;
  std::size_t resolvedTokens = 0;
  std::size_t latticeWords = 0;
  std::vector<std::string> debugWordLines;
  for (const std::string &tok : tokens) {
    std::vector<std::string> ids = source_->wordMemeIds(tok);
    const bool lattice = !ids.empty();
    std::unordered_map<std::string, double> wordMass;
    if (lattice) {
      ++latticeWords;
      const double df = static_cast<double>(std::max<std::size_t>(1, ids.size()));
      for (const auto &id : ids) {
        if (id.empty()) continue;
        double tf = static_cast<double>(source_->wordTf(id, tok));
        if (!(tf > 0.0)) tf = 1.0;
        wordMass[id] = tf / df; /* alpha prior */
      }
    } else {
      wordMass = source_->wordMemeMasses(tok); /* fallback seam */
    }
    if (wordMass.empty()) continue;
    double wordSum = 0.0;
    for (const auto &kv : wordMass) wordSum += std::max(0.0, kv.second);
    if (wordSum <= kEps) continue;
    ++resolvedTokens;
    const double df = static_cast<double>(std::max<std::size_t>(1, wordMass.size()));
    /* hub damping: high-df words (many memes) deposit less per token */
    const double tokenMass =
        std::pow(1.0 + df, -settings_.base.hubDfPower);
    for (const auto &kv : wordMass) {
      if (kv.first.empty() || !(kv.second > 0.0)) continue;
      auto it = ok.find(kv.first);
      if (it == ok.end()) {
        it = ok.emplace(kv.first, resolvable(source_, kv.first)).first;
      }
      if (!it->second) continue; /* must be resolvable by getMemeWords */
      if (settings_.base.perWordNormalize) {
        mass[kv.first] += (kv.second / wordSum) * tokenMass;
      } else {
        mass[kv.first] += kv.second * tokenMass;
      }
    }
    if (settings_.base.debug && debugWordLines.size() < 12) {
      std::vector<std::pair<std::string, double>> top(wordMass.begin(), wordMass.end());
      std::sort(top.begin(), top.end(), [](const auto &a, const auto &b) {
        if (std::abs(a.second - b.second) > kEps) return a.second > b.second;
        return a.first < b.first;
      });
      if (top.size() > 3) top.resize(3);
      std::string line = "[io-decomp][debug] text word=" + tok +
                         " df=" + std::to_string(wordMass.size()) +
                         " mode=" + (lattice ? "lattice" : "masses") + " top=";
      for (std::size_t i = 0; i < top.size(); ++i) {
        if (i) line += ",";
        char buf[64];
        std::snprintf(buf, sizeof(buf), "%.4f", top[i].second);
        line += top[i].first + ":" + buf;
      }
      debugWordLines.push_back(std::move(line));
    }
  }
  if (mass.empty()) {
    if (settings_.base.debug) {
      std::cout << "[io-decomp][debug] text tokens=" << tokens.size()
                << " resolved=0 lattice_words=0 hits=0" << std::endl;
    }
    return out;
  }

  /* Normalise the frame mass to partition-of-unity across tokens. */
  double sum = 0.0;
  for (const auto &kv : mass) sum += kv.second;
  if (sum <= kEps) return out;
  for (auto &kv : mass) kv.second /= sum;

  /* seed candidates BEFORE expansion (debug + tuning). */
  std::vector<std::pair<std::string, double>> seeds(mass.begin(), mass.end());
  std::sort(seeds.begin(), seeds.end(), [](const auto &a, const auto &b) {
    if (std::abs(a.second - b.second) > kEps) return a.second > b.second;
    return a.first < b.first;
  });
  const std::size_t seedCount =
      std::min(settings_.seedLimit, seeds.size());
  if (settings_.base.debug) {
    std::string line = "[io-decomp][debug] text tokens=" +
                       std::to_string(tokens.size()) +
                       " resolved=" + std::to_string(resolvedTokens) +
                       " lattice_words=" + std::to_string(latticeWords) +
                       " seed_candidates=" + std::to_string(seeds.size()) + " top=";
    for (std::size_t i = 0; i < std::min<std::size_t>(5, seeds.size()); ++i) {
      if (i) line += ",";
      char buf[64];
      std::snprintf(buf, sizeof(buf), "%.4f", seeds[i].second);
      line += seeds[i].first + ":" + buf;
    }
    std::cout << line << std::endl;
    for (const auto &w : debugWordLines) std::cout << w << std::endl;
  }

  /* one-hop MemeGraph expansion of the strongest seeds, discounted. */
  if (settings_.base.hopCount > 0 && seedCount > 0) {
    std::unordered_map<std::string, double> added;
    for (std::size_t s = 0; s < seedCount; ++s) {
      if (seeds[s].second < settings_.base.minWeight) continue;
      for (const auto &nb : source_->memeNeighbours(seeds[s].first)) {
        if (nb.first.empty() || !(nb.second > 0.0)) continue;
        auto it = ok.find(nb.first);
        if (it == ok.end())
          it = ok.emplace(nb.first, resolvable(source_, nb.first)).first;
        if (!it->second) continue;
        added[nb.first] += seeds[s].second *
                           settings_.base.expansionDiscount *
                           std::min(1.0, nb.second);
      }
    }
    for (const auto &kv : added) {
      if (!(kv.second > kEps)) continue;
      mass[kv.first] = std::min(1.0, mass[kv.first] + kv.second);
    }
    double s2 = 0.0;
    for (const auto &kv : mass) s2 += kv.second;
    if (s2 <= kEps) return out;
    for (auto &kv : mass) kv.second /= s2;
  }

  std::vector<MemeHit> hits;
  hits.reserve(mass.size());
  for (const auto &kv : mass) {
    if (kv.second + kEps < settings_.base.minWeight) continue;
    MemeHit h;
    h.memeId = kv.first;
    h.weight = clamp01(kv.second);
    h.confidence = clamp01(text.sourceConfidence);
    h.modality = view.modality.empty() ? "text" : view.modality;
    h.spanBegin = view.spanBegin;
    h.spanEnd = view.spanEnd;
    h.extractorId = id();
    if (h.weight > 0.0) hits.push_back(std::move(h));
  }
  std::sort(hits.begin(), hits.end(), [](const MemeHit &a, const MemeHit &b) {
    if (std::abs(a.weight - b.weight) > kEps) return a.weight > b.weight;
    return a.memeId < b.memeId;
  });
  if (hits.size() > settings_.base.maxHits) hits.resize(settings_.base.maxHits);
  /* Keep the A4 row scale meaningful: after minWeight/maxHits filtering,
     renormalise the kept top hits back to partition of unity (sum == 1). */
  double finalSum = 0.0;
  for (const auto &h : hits) finalSum += h.weight;
  if (finalSum > kEps)
    for (auto &h : hits) h.weight = clamp01(h.weight / finalSum);
  if (settings_.base.debug) {
    std::string line = "[io-decomp][debug] text post_expansion hits=" +
                       std::to_string(hits.size()) + " sum=";
    char b1[64];
    std::snprintf(b1, sizeof(b1), "%.4f", finalSum);
    line += b1;
    line += " top_share=";
    char b2[64];
    std::snprintf(b2, sizeof(b2), "%.4f",
                  hits.empty() ? 0.0 : hits.front().weight);
    line += b2;
    line += " top=";
    for (std::size_t i = 0; i < std::min<std::size_t>(8, hits.size()); ++i) {
      if (i) line += ",";
      char buf[64];
      std::snprintf(buf, sizeof(buf), "%.4f", hits[i].weight);
      line += hits[i].memeId + ":" + buf;
    }
    std::cout << line << std::endl;
  }
  out.hits = std::move(hits);
  return out;
}

/* -------------------------------------------------------------- signal #2 */

SignalMemeProducer::SignalMemeProducer(std::shared_ptr<IMemeSource> source,
                                       SignalMemeSettings settings)
    : source_(std::move(source)), settings_(std::move(settings)) {
  rebuildPrototypes();
}

void SignalMemeProducer::rebuildPrototypes() {
  prototypes_.clear();
  prototypeDim_ = 0;
  if (!source_) return;
  const std::size_t dim = std::max<std::size_t>(2, settings_.prototypeDim);
  const auto ids = source_->listMemeIds(settings_.prototypeLimit);
  std::vector<std::pair<std::string, std::vector<float>>> list;
  for (const auto &id : ids) {
    std::vector<float> p = source_->memePrototype(id, dim);
    if (p.size() != dim) continue;
    const double n = l2norm(p);
    if (n <= kEps) continue;
    for (float &x : p) x = static_cast<float>(x / n);
    list.emplace_back(id, std::move(p));
  }
  if (list.empty()) return;
  prototypeDim_ = dim;
  prototypes_ = std::move(list);
}

void SignalMemeProducer::setPrototypes(
    std::vector<std::pair<std::string, std::vector<float>>> prototypes) {
  prototypes_.clear();
  prototypeDim_ = 0;
  for (auto &p : prototypes) {
    if (p.first.empty() || p.second.empty()) continue;
    if (prototypeDim_ == 0) prototypeDim_ = p.second.size();
    if (p.second.size() != prototypeDim_) continue;
    const double n = l2norm(p.second);
    if (n <= kEps) continue;
    for (float &x : p.second) x = static_cast<float>(x / n);
    prototypes_.emplace_back(p.first, std::move(p.second));
  }
}

std::vector<std::string> SignalMemeProducer::prototypeIds() const {
  std::vector<std::string> ids;
  ids.reserve(prototypes_.size());
  for (const auto &p : prototypes_) ids.push_back(p.first);
  return ids;
}

FrameMemeSet SignalMemeProducer::produce(const SignalMatrixView &view,
                                         const TextCompanion &) {
  FrameMemeSet out;
  out.frameIndex = static_cast<std::uint64_t>(std::max<std::int64_t>(
      0, view.timeMs));
  out.timeMs = view.timeMs;
  if (!settings_.base.enabled || !source_ || prototypes_.empty()) return out;
  if (view.rows.empty() || view.dim == 0) return out;
  const std::size_t dim = prototypeDim_ ? prototypeDim_ : view.dim;
  if (dim != view.dim) return out; /* prototype space must match row width */

  /* Pooled descriptor: grouped mean + std over columns and frames. */
  const std::size_t groups = std::max<std::size_t>(1, dim / 2);
  std::vector<float> desc(2 * groups, 0.0f);
  std::vector<double> sum(groups, 0.0), sum2(groups, 0.0);
  std::vector<std::size_t> count(groups, 0);
  std::size_t frames = 0;
  for (const auto &row : view.rows) {
    if (row.size() != view.dim) continue;
    for (std::size_t d = 0; d < view.dim; ++d) {
      const std::size_t g = std::min(groups - 1, d * groups / view.dim);
      sum[g] += row[d];
      sum2[g] += static_cast<double>(row[d]) * row[d];
      ++count[g];
    }
    ++frames;
  }
  if (frames == 0) return out;
  for (std::size_t g = 0; g < groups; ++g) {
    if (count[g] == 0) continue;
    const double m = sum[g] / count[g];
    const double var = std::max(0.0, sum2[g] / count[g] - m * m);
    desc[g] = static_cast<float>(m);
    desc[groups + g] = static_cast<float>(std::sqrt(var));
  }
  const double dn = l2norm(desc);
  if (dn <= kEps) return out;
  for (float &x : desc) x = static_cast<float>(x / dn);

  std::vector<std::pair<std::string, double>> scored;
  scored.reserve(prototypes_.size());
  for (const auto &p : prototypes_)
    scored.emplace_back(p.first, cosine(desc, p.second));
  std::sort(scored.begin(), scored.end(), [](const auto &a, const auto &b) {
    if (std::abs(a.second - b.second) > kEps) return a.second > b.second;
    return a.first < b.first;
  });
  const std::size_t k = std::min(settings_.topK, scored.size());
  if (k == 0) return out;
  std::vector<std::pair<std::string, double>> top(scored.begin(),
                                                  scored.begin() + k);

  /* softmax weights over the top-k cosines (partition of unity). */
  const double temp = settings_.temperature > kEps ? settings_.temperature : 1.0;
  std::vector<double> w(k, 0.0);
  const double peak = top.front().second;
  double denom = 0.0;
  for (std::size_t i = 0; i < k; ++i) {
    w[i] = std::exp((top[i].second - peak) / temp);
    denom += w[i];
  }
  const double margin =
      k >= 2 ? std::max(0.0, top[0].second - top[1].second) : top[0].second;
  std::vector<MemeHit> hits;
  hits.reserve(k);
  for (std::size_t i = 0; i < k; ++i) {
    const double weight = denom > kEps ? w[i] / denom : 0.0;
    if (weight + kEps < settings_.base.minWeight) continue;
    MemeHit h;
    h.memeId = top[i].first;
    h.weight = clamp01(weight);
    h.confidence = clamp01(margin);
    h.modality = view.modality.empty() ? "signal" : view.modality;
    h.spanBegin = view.spanBegin;
    h.spanEnd = view.spanEnd;
    h.extractorId = id();
    if (h.weight > 0.0) hits.push_back(std::move(h));
  }
  if (hits.empty()) return out;
  if (hits.size() > settings_.base.maxHits) hits.resize(settings_.base.maxHits);
  double s = 0.0;
  for (const auto &h : hits) s += h.weight;
  if (s > kEps)
    for (auto &h : hits) h.weight = clamp01(h.weight / s);
  out.hits = std::move(hits);
  return out;
}

/* --------------------------------------------------------------- service */

MemeProducerService &memeProducerService() {
  return MemeProducerService::instance();
}

MemeProducerService &MemeProducerService::instance() {
  static MemeProducerService g;
  return g;
}

void MemeProducerService::configure(const TextMemeSettings &text,
                                    const SignalMemeSettings &signal,
                                    std::shared_ptr<IMemeSource> source) {
  std::lock_guard<std::mutex> lock(mu_);
  registry_ = std::make_unique<ExtractorRegistry>();
  if (source) {
    auto tp = std::make_shared<TextMemeProducer>(source, text);
    auto sp = std::make_shared<SignalMemeProducer>(source, signal);
    (void)registry_->registerExtractor(tp);
    (void)registry_->registerExtractor(sp);
  }
  /* v10.1 audio environment-sound decomposer (io.decomp.audioEnv.enabled,
     default off): register OUR audio channel extractor in the same registry as
     the meme producers.  It is intentionally NOT an IMemeProducer: it consumes
     raw 16 kHz PCM (not a pooled matrix view) and the audio unit path calls it
     through decomposeAudioUnit(); registration keeps the IExtractor contract
     live (list/find/extract) without touching the producer fusion. */
  if (phoenix::io::decomp::audioenv::audioEnvEnabled()) {
    auto env = phoenix::io::decomp::audioenv::audioEnvDecomposer();
    if (env && env->ready()) (void)registry_->registerExtractor(env);
  }
  configured_ = true;
  enabled_ = text.base.enabled || signal.base.enabled;
  aliasTable_ = text.base.aliasTable.empty() ? signal.base.aliasTable
                                             : text.base.aliasTable;
  maxHits_ = std::max<std::size_t>(1, std::max(text.base.maxHits,
                                               signal.base.maxHits));
  artifactDir_ = text.base.artifactDir.empty() ? signal.base.artifactDir
                                               : text.base.artifactDir;
  artifactMaxHits_ = std::max<std::size_t>(
      1, std::min<std::size_t>(64, text.base.artifactMaxHits));
  tickLog_ = text.base.tickLog || signal.base.tickLog;
  tickCounts_.clear();
  artifactWrites_ = 0;
}

void MemeProducerService::clearForTest() {
  std::lock_guard<std::mutex> lock(mu_);
  registry_ = std::make_unique<ExtractorRegistry>();
  configured_ = false;
  enabled_ = false;
  maxHits_ = 24;
  aliasTable_.clear();
  artifactDir_.clear();
  artifactMaxHits_ = 32;
  tickLog_ = true;
  tickCounts_.clear();
  artifactWrites_ = 0;
}

bool MemeProducerService::enabled() const {
  std::lock_guard<std::mutex> lock(mu_);
  return configured_ && enabled_;
}

std::vector<std::string> MemeProducerService::producerIds() const {
  std::lock_guard<std::mutex> lock(mu_);
  return registry_ ? registry_->list() : std::vector<std::string>{};
}

std::size_t MemeProducerService::artifactWrites() const {
  std::lock_guard<std::mutex> lock(mu_);
  return artifactWrites_;
}

FrameMemeSet MemeProducerService::produce(const SignalMatrixView &view,
                                          const TextCompanion &text,
                                          bool *usedText, bool *usedSignal) {
  return produce(view, text, usedText, usedSignal, std::string());
}

FrameMemeSet MemeProducerService::produce(
    const SignalMatrixView &view, const TextCompanion &text, bool *usedText,
    bool *usedSignal, const std::string &scope,
    const nlohmann::json *lineage_binding) {
  if (usedText) *usedText = false;
  if (usedSignal) *usedSignal = false;
  std::size_t maxHits = 24;
  std::string artifactDir;
  std::size_t artifactMaxHits = 32;
  bool tickLog = true;
  {
    std::lock_guard<std::mutex> lock(mu_);
    if (!configured_ || !enabled_) return {};
    maxHits = maxHits_;
    artifactDir = artifactDir_;
    artifactMaxHits = artifactMaxHits_;
    tickLog = tickLog_;
  }
  std::vector<FrameMemeSet> sets;
  const bool hasText = !text.empty();
  const bool hasSignal = !view.empty();
  for (const auto &id : producerIds()) {
    auto extractor = registry_ ? registry_->find(id) : nullptr;
    auto *producer = dynamic_cast<IMemeProducer *>(extractor.get());
    if (!producer || !producer->enabled()) continue;
    const bool isText = producer->id() == "text-meme/1";
    const bool isSignal = producer->id() == "signal-meme/1";
    if (isText && !hasText) continue;
    if (isSignal && !hasSignal) continue;
    FrameMemeSet s = producer->produce(view, text);
    if (!s.empty()) {
      std::cout << "[io-decomp] meme producer id=" << producer->id()
                << " hits=" << s.size()
                << " top=" << s.hits.front().memeId << std::endl;
      if (isText && usedText) *usedText = true;
      if (isSignal && usedSignal) *usedSignal = true;
      sets.push_back(std::move(s));
    }
  }
  FrameMemeSet fused;
  if (!sets.empty()) {
    std::vector<MemeHit> all;
    for (auto &s : sets)
      for (auto &h : s.hits) all.push_back(std::move(h));
    /* Fuse through the same union/PoU contract as every other producer. */
    std::vector<FrameMemeSet> one;
    FrameMemeSet merged;
    merged.frameIndex = static_cast<std::uint64_t>(std::max<std::int64_t>(
        0, view.timeMs));
    merged.timeMs = view.timeMs;
    merged.hits = std::move(all);
    one.push_back(std::move(merged));
    fused = fuseMemeSets(one);
    if (fused.hits.size() > maxHits) fused.hits.resize(maxHits);
    double s = 0.0;
    for (const auto &h : fused.hits) s += h.weight;
    if (s > 1.0 + kEps && s > 0.0)
      for (auto &h : fused.hits) h.weight = clamp01(h.weight / s);
  }
  /* v2 COVERAGE + PERSISTENCE: every scoped call gets a per-mission tick
     counter line (even when the producer set is empty) and a bounded
     FrameMemeSet artifact line, so coverage/Jaccard/entropy are computable. */
  if (!scope.empty()) {
    std::size_t tick = 0;
    {
      std::lock_guard<std::mutex> lock(mu_);
      tick = ++tickCounts_[scope];
    }
    if (tickLog) {
      std::cout << "[io-decomp] meme producer tick scope=" << scope
                << " tick=" << tick << " hits=" << fused.hits.size()
                << " top="
                << (fused.hits.empty() ? std::string("-")
                                       : fused.hits.front().memeId)
                << std::endl;
    }
    appendArtifact(artifactDir, scope, tick, view, fused, artifactMaxHits,
                   lineage_binding);
    {
      std::lock_guard<std::mutex> lock(mu_);
      ++artifactWrites_;
    }
  }
  return fused;
}

/* --------------------------------------------------------------- loaders */

TextMemeSettings loadTextMemeSettings() {
  TextMemeSettings s;
  s.base.enabled = phoenix::resolveConfig<bool>(
      "io.memeProducer.enabled", false, "AI_IO_MEME_PRODUCER_ENABLED");
  s.base.maxHits = static_cast<std::size_t>(std::max(
      1, phoenix::resolveConfig<int>("io.memeProducer.maxHits", 24,
                                     "AI_IO_MEME_PRODUCER_MAX_HITS")));
  s.base.minWeight = std::max(
      0.0, std::min(1.0, phoenix::resolveConfig<double>(
                             "io.memeProducer.minWeight", 0.01,
                             "AI_IO_MEME_PRODUCER_MIN_WEIGHT")));
  s.base.hopCount = std::max(
      0, std::min(2, phoenix::resolveConfig<int>(
                         "io.memeProducer.hops", 1,
                         "AI_IO_MEME_PRODUCER_HOPS")));
  s.base.expansionDiscount = std::max(
      0.0, std::min(1.0, phoenix::resolveConfig<double>(
                             "io.memeProducer.expansionDiscount", 0.20,
                             "AI_IO_MEME_PRODUCER_EXPANSION_DISCOUNT")));
  s.base.perWordNormalize = phoenix::resolveConfig<bool>(
      "io.memeProducer.perWordNormalize", true,
      "AI_IO_MEME_PRODUCER_PER_WORD_NORMALIZE");
  s.base.hubDfPower = std::max(
      0.0, std::min(4.0, phoenix::resolveConfig<double>(
                            "io.memeProducer.hubDfPower", 1.0,
                            "AI_IO_MEME_PRODUCER_HUB_DF_POWER")));
  s.base.debug = phoenix::resolveConfig<bool>(
      "io.memeProducer.debug", false, "AI_IO_MEME_PRODUCER_DEBUG");
  s.base.artifactDir = phoenix::resolveConfig<std::string>(
      "io.memeProducer.artifactDir", std::string(),
      "AI_IO_MEME_PRODUCER_ARTIFACT_DIR");
  s.base.artifactMaxHits = static_cast<std::size_t>(std::max(
      1, phoenix::resolveConfig<int>(
             "io.memeProducer.artifactMaxHits", 32,
             "AI_IO_MEME_PRODUCER_ARTIFACT_MAX_HITS")));
  s.base.tickLog = phoenix::resolveConfig<bool>(
      "io.memeProducer.tickLog", true, "AI_IO_MEME_PRODUCER_TICK_LOG");
  s.base.aliasTable = phoenix::resolveConfig<std::string>(
      "io.memeProducer.aliasTable", std::string(),
      "AI_IO_MEME_PRODUCER_ALIAS_TABLE");
  s.seedLimit = static_cast<std::size_t>(std::max(
      1, phoenix::resolveConfig<int>("io.memeProducer.seedLimit", 8,
                                     "AI_IO_MEME_PRODUCER_SEED_LIMIT")));
  return s;
}

SignalMemeSettings loadSignalMemeSettings() {
  SignalMemeSettings s;
  s.base = loadTextMemeSettings().base;
  s.prototypeDim = static_cast<std::size_t>(std::max(
      2, phoenix::resolveConfig<int>("io.memeProducer.prototypeDim", 128,
                                     "AI_IO_MEME_PRODUCER_PROTOTYPE_DIM")));
  s.prototypeLimit = static_cast<std::size_t>(std::max(
      1, phoenix::resolveConfig<int>("io.memeProducer.prototypeLimit", 512,
                                     "AI_IO_MEME_PRODUCER_PROTOTYPE_LIMIT")));
  s.topK = std::max<std::size_t>(
      1, static_cast<std::size_t>(phoenix::resolveConfig<int>(
             "io.memeProducer.topK", 8, "AI_IO_MEME_PRODUCER_TOPK")));
  s.temperature = std::max(
      0.01, phoenix::resolveConfig<double>(
                "io.memeProducer.temperature", 0.15,
                "AI_IO_MEME_PRODUCER_TEMPERATURE"));
  return s;
}

}  // namespace memetic
}  // namespace phoenix
