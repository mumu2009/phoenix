/* Tests for the v10.1 meme producer v1 (meme_producer.{hpp,cpp}).

   Pinned behaviour:
     (a) text-grounded producer #1 yields the expected meme ids from a
         synthetic word->meme source, partition-of-unity <= 1, and drops
         meme ids that KVMStore::getMemeWords cannot resolve;
     (b) signal-only producer #2 with seeded prototypes returns deterministic
         top-k hits with stable ordering;
     (c) A4 fallback end-to-end: a unit carrying only a memeSet emits its rows
         exactly once, N == hits, dim == io.decomp.unitQueryDim;
     (d) flag OFF: no memeSet, no rows, no producer path.
*/
#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include "inference_unit_pipeline.hpp"
#include "io_decomp_config.hpp"
#include "meme_producer.hpp"
#include "memetic_frame.hpp"

namespace {

using phoenix::memetic::FrameMemeSet;
using phoenix::memetic::IMemeSource;
using phoenix::memetic::MemeProducerService;
using phoenix::memetic::MemeProducerSettings;
using phoenix::memetic::SignalMemeProducer;
using phoenix::memetic::SignalMemeSettings;
using phoenix::memetic::SignalMatrixView;
using phoenix::memetic::TextCompanion;
using phoenix::memetic::TextMemeProducer;
using phoenix::memetic::TextMemeSettings;

class FakeSource : public IMemeSource {
 public:
  std::unordered_map<std::string, std::unordered_map<std::string, double>> words;
  std::unordered_map<std::string, std::vector<std::string>> wordIds;
  std::unordered_map<std::string, int> wordTfs; /* key: word + "\x1f" + meme */
  std::unordered_map<std::string, std::vector<std::string>> wordLists;
  std::unordered_map<std::string, std::vector<std::pair<std::string, double>>>
      neighbours;
  std::vector<std::string> memeIds;

  std::unordered_map<std::string, double> wordMemeMasses(
      const std::string &word) override {
    auto it = words.find(word);
    return it == words.end() ? std::unordered_map<std::string, double>{}
                             : it->second;
  }
  std::vector<std::string> memeWords(const std::string &memeId) override {
    auto it = wordLists.find(memeId);
    return it == wordLists.end() ? std::vector<std::string>{} : it->second;
  }
  std::vector<std::string> wordMemeIds(const std::string &word) override {
    auto it = wordIds.find(word);
    return it == wordIds.end() ? std::vector<std::string>{} : it->second;
  }
  int wordTf(const std::string &memeId, const std::string &word) override {
    auto it = wordTfs.find(word + "\x1f" + memeId);
    return it == wordTfs.end() ? 0 : it->second;
  }
  std::vector<std::pair<std::string, double>> memeNeighbours(
      const std::string &memeId) override {
    auto it = neighbours.find(memeId);
    return it == neighbours.end()
               ? std::vector<std::pair<std::string, double>>{}
               : it->second;
  }
  std::vector<std::string> listMemeIds(std::size_t limit) override {
    std::vector<std::string> out = memeIds;
    if (limit > 0 && out.size() > limit) out.resize(limit);
    return out;
  }
  std::vector<float> memePrototype(const std::string &, std::size_t dim) override {
    return std::vector<float>(dim, 0.0f);
  }

  void addWord(const std::string &word,
               std::initializer_list<std::pair<const std::string, double>> ms) {
    words[word] = std::unordered_map<std::string, double>(ms);
  }
  void addLattice(const std::string &word, std::vector<std::string> ids,
                  int tf = 1) {
    wordIds[word] = std::move(ids);
    for (const auto &id : wordIds[word]) wordTfs[word + "\x1f" + id] = tf;
  }
  void resolvable(const std::string &memeId) {
    wordLists[memeId] = {"word-of-" + memeId};
    memeIds.push_back(memeId);
  }
};

TextMemeSettings textSettings(bool on) {
  TextMemeSettings s;
  s.base.enabled = on;
  s.base.maxHits = 16;
  s.base.minWeight = 0.0;
  s.base.hopCount = 1;
  s.base.expansionDiscount = 0.5;
  s.seedLimit = 4;
  return s;
}

SignalMemeSettings signalSettings(bool on) {
  SignalMemeSettings s;
  s.base.enabled = on;
  s.base.maxHits = 8;
  s.base.minWeight = 0.0;
  s.prototypeDim = 8;
  s.prototypeLimit = 16;
  s.topK = 3;
  s.temperature = 0.15;
  return s;
}

bool hasMeme(const FrameMemeSet &s, const std::string &id) {
  for (const auto &h : s.hits)
    if (h.memeId == id) return true;
  return false;
}

double weightSum(const FrameMemeSet &s) {
  double sum = 0.0;
  for (const auto &h : s.hits) sum += h.weight;
  return sum;
}

}  // namespace

/* (a) text producer: expected ids, PoU, resolvability filter. */
TEST(MemeProducerTest, TextGroundedProducesExpectedMemes) {
  auto src = std::make_shared<FakeSource>();
  src->addWord("alpha", {{"m1", 1.0}, {"m2", 0.4}});
  src->addWord("beta", {{"m2", 0.6}, {"m3", 0.2}});
  src->addWord("hub", {{"unresolvable", 5.0}});  /* must be dropped */
  src->resolvable("m1");
  src->resolvable("m2");
  src->resolvable("m3");
  src->resolvable("m4");  /* reachable only via expansion */
  src->neighbours["m1"] = {{"m4", 0.5}};

  TextMemeProducer producer(src, textSettings(true));
  TextCompanion text;
  text.prompt = "alpha beta hub";
  text.sourceConfidence = 0.9;
  const auto set = producer.produce(SignalMatrixView{}, text);

  ASSERT_GE(set.size(), 3u);
  EXPECT_TRUE(hasMeme(set, "m1"));
  EXPECT_TRUE(hasMeme(set, "m2"));
  EXPECT_TRUE(hasMeme(set, "m3"));
  EXPECT_TRUE(hasMeme(set, "m4"));       /* one-hop discounted expansion */
  EXPECT_FALSE(hasMeme(set, "unresolvable"));
  EXPECT_LE(weightSum(set), 1.0 + 1e-9);
  for (const auto &h : set.hits) {
    EXPECT_FALSE(src->memeWords(h.memeId).empty());
    EXPECT_GE(h.weight, 0.0);
    EXPECT_LE(h.weight, 1.0);
    EXPECT_NEAR(h.confidence, 0.9, 1e-9);
    EXPECT_EQ(h.extractorId, "text-meme/1");
  }
  /* deterministic: same input -> identical ordering */
  const auto again = producer.produce(SignalMatrixView{}, text);
  ASSERT_EQ(again.hits.size(), set.hits.size());
  for (std::size_t i = 0; i < set.hits.size(); ++i)
    EXPECT_EQ(again.hits[i].memeId, set.hits[i].memeId);
}

/* (b) signal producer: seeded prototypes, top-k, stable ordering. */
TEST(MemeProducerTest, SignalProducerTopKStableWithSeededPrototypes) {
  auto src = std::make_shared<FakeSource>();
  SignalMemeProducer producer(src, signalSettings(true));
  const std::vector<float> a{1, 0, 0, 0, 0, 0, 0, 0};
  const std::vector<float> b{0, 1, 0, 0, 0, 0, 0, 0};
  const std::vector<float> c{0.7f, 0.7f, 0, 0, 0, 0, 0, 0};
  producer.setPrototypes({{"proto_a", a}, {"proto_b", b}, {"proto_c", c}});
  ASSERT_EQ(producer.prototypeCount(), 3u);

  SignalMatrixView view;
  view.dim = 8;
  view.modality = "image";
  view.rows = {std::vector<float>(8, 0.0f), std::vector<float>(8, 0.0f)};
  for (std::size_t d = 0; d < 8; ++d)
    view.rows[0][d] = view.rows[1][d] = (d == 0) ? 1.0f : 0.05f;

  const auto set = producer.produce(view, TextCompanion{});
  ASSERT_FALSE(set.hits.empty());
  EXPECT_EQ(set.hits.front().memeId, "proto_a");
  EXPECT_LE(weightSum(set), 1.0 + 1e-9);
  EXPECT_GE(set.hits.front().confidence, 0.0);
  EXPECT_EQ(set.hits.front().extractorId, "signal-meme/1");
  const auto again = producer.produce(view, TextCompanion{});
  ASSERT_EQ(again.hits.size(), set.hits.size());
  for (std::size_t i = 0; i < set.hits.size(); ++i)
    EXPECT_EQ(again.hits[i].memeId, set.hits[i].memeId);
  /* empty view -> no hits (text-only fallback must not fabricate rows). */
  EXPECT_TRUE(producer.produce(SignalMatrixView{}, TextCompanion{}).empty());
}

/* (c) A4 end-to-end: only a memeSet -> rows once, N == hits, dim == config. */
TEST(MemeProducerTest, A4FallbackFromMemeSetOnly) {
  auto src = std::make_shared<FakeSource>();
  src->addWord("alpha", {{"m1", 1.0}, {"m2", 0.5}});
  src->resolvable("m1");
  src->resolvable("m2");
  TextMemeProducer producer(src, textSettings(true));
  TextCompanion text;
  text.prompt = "alpha";
  const FrameMemeSet set = producer.produce(SignalMatrixView{}, text);
  ASSERT_FALSE(set.empty());

  const std::size_t dim =
      static_cast<std::size_t>(phoenix::io::decomp::defaults().unitQueryDim);
  EXPECT_EQ(dim, 128u);
  std::vector<std::vector<float>> rows;
  EXPECT_TRUE(phoenix::inference::unitRowsFromMemeSetFallback(
      {}, set, true, dim, rows));
  ASSERT_EQ(rows.size(), set.size());
  for (const auto &row : rows) EXPECT_EQ(row.size(), dim);
  /* one packet for the whole fused frame */
  const auto io = phoenix::inference::unitQueryFromRows(rows, "text");
  ASSERT_EQ(io.rows.size(), set.size());
  /* a unit that already has matrix rows keeps them (precedence) */
  const std::vector<std::vector<float>> existing(2, std::vector<float>(4096, 0.1f));
  std::vector<std::vector<float>> untouched;
  EXPECT_FALSE(phoenix::inference::unitRowsFromMemeSetFallback(
      existing, set, true, dim, untouched));
  EXPECT_TRUE(untouched.empty());
}

/* (d) flag OFF: no producer path, no memeSet, no rows. */
TEST(MemeProducerTest, FlagOffLeavesLegacyPath) {
  auto src = std::make_shared<FakeSource>();
  src->addWord("alpha", {{"m1", 1.0}});
  src->resolvable("m1");
  auto &svc = MemeProducerService::instance();
  svc.configure(textSettings(false), signalSettings(false), src);
  EXPECT_FALSE(svc.enabled());
  std::vector<std::vector<float>> rows;
  EXPECT_FALSE(phoenix::inference::unitRowsFromMemeSetFallback(
      {}, FrameMemeSet{}, true, 128, rows));
  EXPECT_TRUE(rows.empty());
  svc.clearForTest();
  EXPECT_FALSE(svc.enabled());
  EXPECT_TRUE(svc.producerIds().empty());
}

/* v2 specificity: raw getWordMemeSet + wordTf alpha lattice spreads the frame
   across each token's own memes instead of collapsing to one hub meme. */
TEST(MemeProducerTest, AlphaLatticeSpreadsAcrossTokens) {
  auto src = std::make_shared<FakeSource>();
  src->addLattice("alpha", {"m1", "m2"}, 1);
  src->addLattice("beta", {"m3", "m4"}, 1);
  for (const char *m : {"m1", "m2", "m3", "m4"}) src->resolvable(m);
  TextMemeProducer producer(src, textSettings(true));
  TextCompanion text;
  text.prompt = "alpha beta";
  const auto set = producer.produce(SignalMatrixView{}, text);
  ASSERT_GE(set.size(), 4u);
  for (const char *m : {"m1", "m2", "m3", "m4"}) EXPECT_TRUE(hasMeme(set, m));
  EXPECT_LE(weightSum(set), 1.0 + 1e-9);
  /* no single token owns the frame: top share well below the degenerate 1.0 */
  EXPECT_LT(set.hits.front().weight, 0.9);
  EXPECT_GE(set.hits.front().weight, 0.0);
}

/* v2 persistence + coverage log: a scoped service call writes one bounded
   JSONL line with the full hit set and bumps the artifact counter. */
TEST(MemeProducerTest, ScopedCallPersistsBoundedFrameSet) {
  namespace fs = std::filesystem;
  const fs::path dir = fs::temp_directory_path() / "phx_meme_artifact_test";
  std::error_code ec;
  fs::remove_all(dir, ec);

  auto src = std::make_shared<FakeSource>();
  src->addLattice("alpha", {"m1", "m2"}, 1);
  src->resolvable("m1");
  src->resolvable("m2");
  auto settings = textSettings(true);
  settings.base.artifactDir = dir.string();
  settings.base.artifactMaxHits = 32;
  auto &svc = MemeProducerService::instance();
  svc.configure(settings, signalSettings(false), src);
  ASSERT_TRUE(svc.enabled());

  TextCompanion text;
  text.prompt = "alpha";
  const auto set = svc.produce(SignalMatrixView{}, text, nullptr, nullptr,
                               "mab-99");
  EXPECT_FALSE(set.empty());
  EXPECT_EQ(svc.artifactWrites(), 1u);
  const fs::path file = dir / "mab-99.jsonl";
  ASSERT_TRUE(fs::exists(file));
  std::ifstream in(file);
  std::string line;
  ASSERT_TRUE(std::getline(in, line));
  EXPECT_NE(line.find("\"scope\":\"mab-99\""), std::string::npos);
  EXPECT_NE(line.find("\"hits\""), std::string::npos);
  EXPECT_NE(line.find("\"memeId\""), std::string::npos);
  in.close();
  fs::remove_all(dir, ec);
  svc.clearForTest();
}

/* C20/C21 seam: provenance is copied verbatim only when a caller supplies a
   real binding; the writer never synthesizes event_id/lineage_binding, and
   the core artifact keys cannot be overwritten by provenance. */
TEST(MemeProducerTest, ProvenanceSeamCopiesOnlyCallerBinding) {
  namespace fs = std::filesystem;
  const fs::path dir = fs::temp_directory_path() / "phx_meme_provenance_test";
  std::error_code ec;
  fs::remove_all(dir, ec);

  auto src = std::make_shared<FakeSource>();
  src->addLattice("alpha", {"m1"}, 1);
  src->resolvable("m1");
  auto settings = textSettings(true);
  settings.base.artifactDir = dir.string();
  auto &svc = MemeProducerService::instance();
  svc.configure(settings, signalSettings(false), src);
  ASSERT_TRUE(svc.enabled());

  TextCompanion text;
  text.prompt = "alpha";
  const nlohmann::json binding = {
      {"scope", "must-not-overwrite"},
      {"event_id", "evt/real/1"},
      {"parent_event_id", "evt/real/0"},
      {"lineage_binding", {{"new_artifact_only", true},
                            {"retroactive_injection", false}}}};
  const auto set = svc.produce(SignalMatrixView{}, text, nullptr, nullptr,
                               "mab-100", &binding);
  EXPECT_FALSE(set.empty());
  const fs::path file = dir / "mab-100.jsonl";
  ASSERT_TRUE(fs::exists(file));
  std::ifstream in(file);
  std::string line;
  ASSERT_TRUE(std::getline(in, line));
  const auto j = nlohmann::json::parse(line);
  EXPECT_EQ(j.value("scope", std::string()), "mab-100");
  EXPECT_EQ(j.value("event_id", std::string()), "evt/real/1");
  EXPECT_EQ(j.value("parent_event_id", std::string()), "evt/real/0");
  ASSERT_TRUE(j.contains("lineage_binding"));
  EXPECT_TRUE(j["lineage_binding"].value("new_artifact_only", false));
  in.close();

  /* Null provenance keeps the legacy schema and never invents an event_id. */
  const auto legacy = svc.produce(SignalMatrixView{}, text, nullptr, nullptr,
                                  "mab-101");
  EXPECT_FALSE(legacy.empty());
  std::ifstream lin(dir / "mab-101.jsonl");
  std::string legacyLine;
  ASSERT_TRUE(std::getline(lin, legacyLine));
  const auto lj = nlohmann::json::parse(legacyLine);
  EXPECT_FALSE(lj.contains("event_id"));
  EXPECT_FALSE(lj.contains("lineage_binding"));
  lin.close();

  fs::remove_all(dir, ec);
  svc.clearForTest();
}

/* service: producers registered through ExtractorRegistry; enabled/disabled
   gates the whole path; configured producers are addressable by id. */
TEST(MemeProducerTest, ServiceRegistersProducersAndGatesOnFlag) {
  auto src = std::make_shared<FakeSource>();
  src->addWord("alpha", {{"m1", 1.0}});
  src->resolvable("m1");
  auto &svc = MemeProducerService::instance();
  svc.configure(textSettings(true), signalSettings(false), src);
  EXPECT_TRUE(svc.enabled());
  const auto ids = svc.producerIds();
  ASSERT_EQ(ids.size(), 2u);
  EXPECT_EQ(ids[0], "signal-meme/1");
  EXPECT_EQ(ids[1], "text-meme/1");
  TextCompanion text;
  text.prompt = "alpha";
  bool usedText = false;
  bool usedSignal = false;
  const auto set = svc.produce(SignalMatrixView{}, text, &usedText, &usedSignal);
  EXPECT_FALSE(set.empty());
  EXPECT_TRUE(usedText);
  EXPECT_FALSE(usedSignal);
  svc.clearForTest();
}
