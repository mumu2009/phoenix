/* meme_producer.cpp - v10.1 meme producer v1 (see meme_producer.hpp).
   Pure producer math + a process-wide service; the product-specific
   KVMStore/MemeGraph adapter lives in main_hub_parts/116 (RuntimeMemeSource).
   No writes to any store; only reads through IMemeSource. */

#include "meme_producer.hpp"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <iostream>
#include <limits>
#include <mutex>
#include <unordered_set>

#include "phoenix_config.hpp"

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

  /* alpha-conditioned word->meme masses (RuntimeBase::mapWordsToMemes). */
  std::unordered_map<std::string, double> mass;
  std::unordered_map<std::string, bool> ok;
  for (const std::string &tok : tokens) {
    const auto wordMasses = source_->wordMemeMasses(tok);
    if (wordMasses.empty()) continue;
    /* hub words (many candidate memes) deposit less: idf-ish scale. */
    const double scale =
        1.0 / std::log(2.0 + static_cast<double>(wordMasses.size()));
    for (const auto &kv : wordMasses) {
      if (kv.first.empty() || !(kv.second > 0.0)) continue;
      auto it = ok.find(kv.first);
      if (it == ok.end()) {
        it = ok.emplace(kv.first, resolvable(source_, kv.first)).first;
      }
      if (!it->second) continue; /* must be resolvable by getMemeWords */
      mass[kv.first] += kv.second * scale;
    }
  }
  if (mass.empty()) return out;

  /* partition of unity over the whole text producer. */
  double sum = 0.0;
  for (const auto &kv : mass) sum += kv.second;
  if (sum <= kEps) return out;
  for (auto &kv : mass) kv.second /= sum;

  /* one-hop MemeGraph expansion of the strongest seeds, discounted. */
  if (settings_.base.hopCount > 0 && settings_.seedLimit > 0) {
    std::vector<std::pair<std::string, double>> seeds(mass.begin(), mass.end());
    std::sort(seeds.begin(), seeds.end(), [](const auto &a, const auto &b) {
      if (std::abs(a.second - b.second) > kEps) return a.second > b.second;
      return a.first < b.first;
    });
    if (seeds.size() > settings_.seedLimit) seeds.resize(settings_.seedLimit);
    std::unordered_map<std::string, double> added;
    for (const auto &seed : seeds) {
      if (seed.second < settings_.base.minWeight) continue;
      for (const auto &nb : source_->memeNeighbours(seed.first)) {
        if (nb.first.empty() || !(nb.second > 0.0)) continue;
        auto it = ok.find(nb.first);
        if (it == ok.end())
          it = ok.emplace(nb.first, resolvable(source_, nb.first)).first;
        if (!it->second) continue;
        added[nb.first] += seed.second *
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
  double finalSum = 0.0;
  for (const auto &h : hits) finalSum += h.weight;
  if (finalSum > 1.0 + kEps && finalSum > 0.0)
    for (auto &h : hits) h.weight = clamp01(h.weight / finalSum);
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
  configured_ = true;
  enabled_ = text.base.enabled || signal.base.enabled;
  aliasTable_ = text.base.aliasTable.empty() ? signal.base.aliasTable
                                             : text.base.aliasTable;
  maxHits_ = std::max<std::size_t>(1, std::max(text.base.maxHits,
                                               signal.base.maxHits));
}

void MemeProducerService::clearForTest() {
  std::lock_guard<std::mutex> lock(mu_);
  registry_ = std::make_unique<ExtractorRegistry>();
  configured_ = false;
  enabled_ = false;
  maxHits_ = 16;
  aliasTable_.clear();
}

bool MemeProducerService::enabled() const {
  std::lock_guard<std::mutex> lock(mu_);
  return configured_ && enabled_;
}

std::vector<std::string> MemeProducerService::producerIds() const {
  std::lock_guard<std::mutex> lock(mu_);
  return registry_ ? registry_->list() : std::vector<std::string>{};
}

FrameMemeSet MemeProducerService::produce(const SignalMatrixView &view,
                                          const TextCompanion &text,
                                          bool *usedText, bool *usedSignal) {
  if (usedText) *usedText = false;
  if (usedSignal) *usedSignal = false;
  std::size_t maxHits = 16;
  {
    std::lock_guard<std::mutex> lock(mu_);
    if (!configured_ || !enabled_) return {};
    maxHits = maxHits_;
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
  if (sets.empty()) return {};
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
  FrameMemeSet fused = fuseMemeSets(one);
  if (fused.hits.size() > maxHits) fused.hits.resize(maxHits);
  double s = 0.0;
  for (const auto &h : fused.hits) s += h.weight;
  if (s > 1.0 + kEps && s > 0.0)
    for (auto &h : fused.hits) h.weight = clamp01(h.weight / s);
  return fused;
}

/* --------------------------------------------------------------- loaders */

TextMemeSettings loadTextMemeSettings() {
  TextMemeSettings s;
  s.base.enabled = phoenix::resolveConfig<bool>(
      "io.memeProducer.enabled", false, "AI_IO_MEME_PRODUCER_ENABLED");
  s.base.maxHits = static_cast<std::size_t>(std::max(
      1, phoenix::resolveConfig<int>("io.memeProducer.maxHits", 16,
                                     "AI_IO_MEME_PRODUCER_MAX_HITS")));
  s.base.minWeight = std::max(
      0.0, std::min(1.0, phoenix::resolveConfig<double>(
                             "io.memeProducer.minWeight", 0.05,
                             "AI_IO_MEME_PRODUCER_MIN_WEIGHT")));
  s.base.hopCount = std::max(
      0, std::min(2, phoenix::resolveConfig<int>(
                         "io.memeProducer.hops", 1,
                         "AI_IO_MEME_PRODUCER_HOPS")));
  s.base.expansionDiscount = std::max(
      0.0, std::min(1.0, phoenix::resolveConfig<double>(
                             "io.memeProducer.expansionDiscount", 0.25,
                             "AI_IO_MEME_PRODUCER_EXPANSION_DISCOUNT")));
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
