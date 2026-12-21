/* meme_producer.hpp - v10.1 meme producer v1 (flag-gated, default OFF).

   Turns one input unit into a FrameMemeSet so the memetic path is no longer
   dormant.  Two producers share one IMemeProducer interface and register in
   the existing ExtractorRegistry:

     TextMemeProducer    text-grounded: tokens -> KVMStore word->meme masses
                         (alpha-conditioned; RuntimeBase::mapWordsToMemes) ->
                         per-meme mass -> optional 1-hop MemeGraph expansion
                         with a discount -> partition of unity.
     SignalMemeProducer  signal-only fallback: pooled statistics of the
                         signal matrix (grouped mean/std) -> cosine to meme
                         prototypes (KVMStore word-centroid embeddings; the
                         same hash space as textToMiniEmbedding) -> softmax
                         top-k hits, confidence = cosine margin.

   IMemeProducer inherits IExtractor (id/modality/extract) so the existing
   ExtractorRegistry stores producers unchanged; `extract` is a thin adapter
   for callers that only have a flat signal span.

   Every hit's memeId is validated through IMemeSource::memeWords() (i.e.
   KVMStore::getMemeWords) before it is emitted.  Fusion reuses
   fuseMemeSets() (union, per-extractor partition of unity, same-source max).

   The product wiring (GatewayServer adapter over RuntimeBase/MemeGraph,
   external_mixed_modal_io attach path, mission-prompt unit) is in 116/main/
   111/external_mixed_modal_io; this pair has no product dependencies so it
   is directly unit-testable.
*/
#pragma once

#include <cstddef>
#include <cstdint>
#include <functional>
#include <memory>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include <nlohmann/json.hpp>

#include "memetic_frame.hpp"

namespace phoenix {
namespace memetic {

/* One signal matrix view (rows may be empty for pure-text units). */
struct SignalMatrixView {
  std::vector<std::vector<float>> rows;
  std::size_t dim{0};
  std::string modality;
  std::int64_t timeMs{0};
  std::int64_t spanBegin{0};
  std::int64_t spanEnd{0};

  bool empty() const { return rows.empty() || dim == 0; }
};

/* Optional text side: mission prompt / ASR transcript / caption / labels. */
struct TextCompanion {
  std::string prompt;
  std::string transcript;
  std::string caption;
  std::string labels;
  double sourceConfidence{1.0};

  bool empty() const {
    return prompt.empty() && transcript.empty() && caption.empty() &&
           labels.empty();
  }
  /* One best available text (prompt > transcript > caption > labels). */
  std::string bestText() const {
    if (!prompt.empty()) return prompt;
    if (!transcript.empty()) return transcript;
    if (!caption.empty()) return caption;
    return labels;
  }
};

/* The product-side seam over KVMStore/MemeGraph.  Everything is read-only. */
class IMemeSource {
 public:
  virtual ~IMemeSource() = default;
  /* alpha-conditioned word -> (memeId -> mass); RuntimeBase::mapWordsToMemes. */
  virtual std::unordered_map<std::string, double> wordMemeMasses(
      const std::string &word) = 0;
  /* KVMStore::getMemeWords — also the resolvability check for every hit. */
  virtual std::vector<std::string> memeWords(const std::string &memeId) = 0;
  /* Raw KVMStore::getWordMemeSet(word): the specific word→meme lattice.
     Default empty keeps older sources/tests working. */
  virtual std::vector<std::string> wordMemeIds(const std::string &word) {
    (void)word;
    return {};
  }
  /* KVMStore::wordTf(memeId, word): alpha = tf/df numerator. */
  virtual int wordTf(const std::string &memeId, const std::string &word) {
    (void)memeId;
    (void)word;
    return 0;
  }
  /* Weighted 1-hop MemeGraph neighbours. */
  virtual std::vector<std::pair<std::string, double>> memeNeighbours(
      const std::string &memeId) = 0;
  /* Graph node ids for the prototype set (bounded by limit). */
  virtual std::vector<std::string> listMemeIds(std::size_t limit) = 0;
  /* Prototype vector (KVMStore word-centroid embedding, dim floats). */
  virtual std::vector<float> memePrototype(const std::string &memeId,
                                           std::size_t dim) = 0;
};

/* Function-table adapter used by the product (GatewayServer binds these to
   RuntimeBase::mapWordsToMemes / getMemeWords and MemeGraph). */
class MemeSourceFns : public IMemeSource {
 public:
  std::function<std::unordered_map<std::string, double>(const std::string &)> wordMemeMassesFn;
  std::function<std::vector<std::string>(const std::string &)> memeWordsFn;
  std::function<std::vector<std::string>(const std::string &)> wordMemeIdsFn;
  std::function<int(const std::string &, const std::string &)> wordTfFn;
  std::function<std::vector<std::pair<std::string, double>>(const std::string &)> memeNeighboursFn;
  std::function<std::vector<std::string>(std::size_t)> listMemeIdsFn;
  std::function<std::vector<float>(const std::string &, std::size_t)> memePrototypeFn;

  std::unordered_map<std::string, double> wordMemeMasses(
      const std::string &word) override {
    return wordMemeMassesFn ? wordMemeMassesFn(word)
                          : std::unordered_map<std::string, double>{};
  }
  std::vector<std::string> memeWords(const std::string &memeId) override {
    return memeWordsFn ? memeWordsFn(memeId) : std::vector<std::string>{};
  }
  std::vector<std::string> wordMemeIds(const std::string &word) override {
    return wordMemeIdsFn ? wordMemeIdsFn(word) : std::vector<std::string>{};
  }
  int wordTf(const std::string &memeId, const std::string &word) override {
    return wordTfFn ? wordTfFn(memeId, word) : 0;
  }
  std::vector<std::pair<std::string, double>> memeNeighbours(
      const std::string &memeId) override {
    return memeNeighboursFn ? memeNeighboursFn(memeId)
                          : std::vector<std::pair<std::string, double>>{};
  }
  std::vector<std::string> listMemeIds(std::size_t limit) override {
    return listMemeIdsFn ? listMemeIdsFn(limit) : std::vector<std::string>{};
  }
  std::vector<float> memePrototype(const std::string &memeId,
                                   std::size_t dim) override {
    return memePrototypeFn ? memePrototypeFn(memeId, dim) : std::vector<float>{};
  }
};

/* Producer settings (defaults = OFF). */
struct MemeProducerSettings {
  bool enabled{false};
  std::size_t maxHits{24};
  double minWeight{0.01};
  int hopCount{1};
  double expansionDiscount{0.20};
  std::string aliasTable; /* reserved; empty = identity */
  /* v2 mechanics */
  bool perWordNormalize{true}; /* each token distributes exactly its own mass */
  double hubDfPower{1.0};      /* token weight /= (1+df)^hubDfPower */
  bool debug{false};           /* AI_IO_MEME_PRODUCER_DEBUG diagnostics */
  std::string artifactDir;     /* AI_IO_MEME_PRODUCER_ARTIFACT_DIR (empty=off) */
  std::size_t artifactMaxHits{32};
  bool tickLog{true};          /* per-mission tick counter log */
};

struct TextMemeSettings {
  MemeProducerSettings base;
  std::size_t seedLimit{8};  /* seeds expanded one hop */
};

struct SignalMemeSettings {
  MemeProducerSettings base;
  std::size_t prototypeDim{128};
  std::size_t prototypeLimit{512};
  std::size_t topK{8};
  double temperature{0.15};
};

class IMemeProducer : public IExtractor {
 public:
  std::string id() const override = 0;
  std::string modality() const override = 0;
  virtual bool enabled() const = 0;
  virtual FrameMemeSet produce(const SignalMatrixView &view,
                               const TextCompanion &text) = 0;

  /* IExtractor adapter: one flat frame -> one-row view, no text. */
  FrameMemeSet extract(std::span<const float> signal,
                       std::size_t frames) override {
    SignalMatrixView v;
    v.rows.push_back(std::vector<float>(signal.begin(), signal.end()));
    v.dim = v.rows.front().size();
    v.spanEnd = static_cast<std::int64_t>(frames);
    return produce(v, TextCompanion{});
  }
};

/* #1 text-grounded (deterministic). */
class TextMemeProducer : public IMemeProducer {
 public:
  TextMemeProducer(std::shared_ptr<IMemeSource> source,
                   TextMemeSettings settings);
  std::string id() const override { return "text-meme/1"; }
  std::string modality() const override { return "text"; }
  bool enabled() const override { return settings_.base.enabled; }
  FrameMemeSet produce(const SignalMatrixView &view,
                       const TextCompanion &text) override;

 private:
  std::shared_ptr<IMemeSource> source_;
  TextMemeSettings settings_;
};

/* #2 signal-only (cheap fallback). */
class SignalMemeProducer : public IMemeProducer {
 public:
  SignalMemeProducer(std::shared_ptr<IMemeSource> source,
                     SignalMemeSettings settings);
  std::string id() const override { return "signal-meme/1"; }
  std::string modality() const override { return "signal"; }
  bool enabled() const override { return settings_.base.enabled; }
  FrameMemeSet produce(const SignalMatrixView &view,
                       const TextCompanion &text) override;

  /* Test/ explicit prototype injection; empty list = rebuild from source. */
  void setPrototypes(std::vector<std::pair<std::string, std::vector<float>>>
                         prototypes);
  std::size_t prototypeCount() const { return prototypes_.size(); }
  std::vector<std::string> prototypeIds() const;

 private:
  void rebuildPrototypes();

  std::shared_ptr<IMemeSource> source_;
  SignalMemeSettings settings_;
  std::vector<std::pair<std::string, std::vector<float>>> prototypes_;
  std::size_t prototypeDim_{0};
};

/* Process-wide producer service (configured once at gateway startup). */
class MemeProducerService {
 public:
  static MemeProducerService &instance();

  void configure(const TextMemeSettings &text,
                 const SignalMemeSettings &signal,
                 std::shared_ptr<IMemeSource> source);
  void clearForTest();

  bool enabled() const;
  /* Fuse producers for one unit.  Returns false when disabled / no hits.
     `scope` (mission id) enables the per-mission tick counter log and the
     bounded FrameMemeSet artifact (one JSONL file per mission). */
  FrameMemeSet produce(const SignalMatrixView &view,
                       const TextCompanion &text, bool *usedText,
                       bool *usedSignal);
  FrameMemeSet produce(const SignalMatrixView &view,
                       const TextCompanion &text, bool *usedText,
                       bool *usedSignal, const std::string &scope,
                       const nlohmann::json *lineage_binding = nullptr);
  std::vector<std::string> producerIds() const;
  std::size_t artifactWrites() const;

 private:
  MemeProducerService() = default;
  mutable std::mutex mu_;
  bool configured_{false};
  bool enabled_{false};
  std::string aliasTable_;
  std::size_t maxHits_{16};
  std::string artifactDir_;
  std::size_t artifactMaxHits_{32};
  bool tickLog_{true};
  std::unordered_map<std::string, std::size_t> tickCounts_;
  std::size_t artifactWrites_{0};
  std::unique_ptr<ExtractorRegistry> registry_;
};

/* Process-wide accessor (function-local static singleton). */
MemeProducerService &memeProducerService();

/* Settings loaders (io.memeProducer.*, env AI_IO_MEME_PRODUCER_*). */
TextMemeSettings loadTextMemeSettings();
SignalMemeSettings loadSignalMemeSettings();

}  // namespace memetic
}  // namespace phoenix
