/* Tests for the memetic-layer half of the high-dim decomposition design
   (doc/v10.1/io_decomposition_design.md §1-§3; impl doc
   doc/v10.1/memetic_frame_impl.md).

   This file is picked up automatically by compile_gtest.bat's
   `for /r "tests\gtest" %%f in (*.cpp)` glob. memetic_frame.cpp must be listed
   in COMMON_SOURCES when the product build is wired (documented seam); the
   sidecar build in the impl doc links it explicitly.

   Pinned behaviour:
     (a) union preserves both channels' memes (concurrency, never averaging)
     (b) per-extractor partition of unity is enforced / renormalised
     (c) same-source + same-meme takes max (isotope credit, no double count)
     (d) alias normalisation happens before the merge
     (e) empty / one-element sets are safe
     (f) memeSetToUnitQuery row count == hits count and each row has `dim`
*/

#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <memory>
#include <string>
#include <unordered_map>
#include <vector>

#include "memetic_frame.hpp"

namespace {

using phoenix::memetic::ExtractorRegistry;
using phoenix::memetic::FrameMemeSet;
using phoenix::memetic::FusionOptions;
using phoenix::memetic::IExtractor;
using phoenix::memetic::MemeHit;
using phoenix::memetic::canonicalMemeId;
using phoenix::memetic::fuseMemeSets;
using phoenix::memetic::memeSetGraphWindow;
using phoenix::memetic::memeSetToUnitQuery;

MemeHit hit(const std::string &id, double w, double c, std::int64_t begin,
            std::int64_t end, const std::string &extractor,
            const std::string &modality = "audio") {
  MemeHit h;
  h.memeId = id;
  h.weight = w;
  h.confidence = c;
  h.modality = modality;
  h.spanBegin = begin;
  h.spanEnd = end;
  h.extractorId = extractor;
  return h;
}

FrameMemeSet setOf(std::uint64_t frame, std::int64_t timeMs,
                   std::vector<MemeHit> hits) {
  FrameMemeSet s;
  s.frameIndex = frame;
  s.timeMs = timeMs;
  s.hits = std::move(hits);
  return s;
}

bool has(const FrameMemeSet &s, const std::string &id) {
  for (const auto &h : s.hits)
    if (h.memeId == id) return true;
  return false;
}

class FakeExtractor : public IExtractor {
 public:
  FakeExtractor(std::string id, std::string modality, std::string meme)
      : id_(std::move(id)), modality_(std::move(modality)), meme_(std::move(meme)) {}
  std::string id() const override { return id_; }
  std::string modality() const override { return modality_; }
  FrameMemeSet extract(std::span<const float>, std::size_t frames) override {
    return setOf(0, 0, {hit(meme_, frames > 0 ? 1.0 : 0.0, 1.0, 0,
                            static_cast<std::int64_t>(frames), id_, modality_)});
  }

 private:
  std::string id_;
  std::string modality_;
  std::string meme_;
};

}  // namespace

/* (a) union in meme space: both channels survive, nothing is averaged. */
TEST(FrameMemeSet, UnionPreservesBothChannelsNoAveraging) {
  const auto a = setOf(7, 1000, {hit("meme_visual", 0.9, 0.8, 0, 576, "env/1", "image")});
  const auto b = setOf(7, 1000, {hit("meme_speech", 0.8, 0.7, 0, 40, "asr/2", "audio")});
  const auto fused = fuseMemeSets({a, b});
  ASSERT_EQ(fused.size(), 2u);
  EXPECT_TRUE(has(fused, "meme_visual"));
  EXPECT_TRUE(has(fused, "meme_speech"));
  /* Never averaged: each keeps its own channel mass (0.45 would mean averaging). */
  for (const auto &h : fused.hits) {
    if (h.memeId == "meme_visual") EXPECT_NEAR(h.weight, 0.9, 1e-9);
    if (h.memeId == "meme_speech") EXPECT_NEAR(h.weight, 0.8, 1e-9);
  }
  EXPECT_LE(fused.partitionOfUnity(), 1.0 + 1e-9);
  EXPECT_EQ(fused.frameIndex, 7u);
  EXPECT_EQ(fused.timeMs, 1000);
}

/* (b) per-extractor partition of unity: sum > 1 is renormalised, ratios kept. */
TEST(FrameMemeSet, PartitionOfUnityEnforcedPerExtractor) {
  FrameMemeSet over;
  over.frameIndex = 1;
  over.hits = {hit("m1", 0.8, 1.0, 0, 1, "env/1"),
               hit("m2", 0.7, 1.0, 1, 2, "env/1"),
               hit("m3", 0.9, 1.0, 2, 3, "env/1")};
  const auto fused = fuseMemeSets({over});
  ASSERT_EQ(fused.size(), 3u);
  double sum = 0.0;
  for (const auto &h : fused.hits) sum += h.weight;
  EXPECT_NEAR(sum, 1.0, 1e-9);
  EXPECT_NEAR(fused.partitionOfUnity(), 1.0, 1e-9);
  /* proportions preserved: 0.8 : 0.7 : 0.9 */
  std::unordered_map<std::string, double> w;
  for (const auto &h : fused.hits) w[h.memeId] = h.weight;
  EXPECT_NEAR(w["m1"] / w["m2"], 0.8 / 0.7, 1e-9);
  EXPECT_NEAR(w["m3"] / w["m2"], 0.9 / 0.7, 1e-9);
  /* an already-valid extractor is untouched */
  FrameMemeSet fine;
  fine.hits = {hit("a", 0.5, 1.0, 0, 1, "env/1"), hit("b", 0.4, 1.0, 1, 2, "env/1")};
  const auto kept = fuseMemeSets({fine});
  for (const auto &h : kept.hits) {
    if (h.memeId == "a") EXPECT_NEAR(h.weight, 0.5, 1e-9);
    if (h.memeId == "b") EXPECT_NEAR(h.weight, 0.4, 1e-9);
  }
}

/* (c) isotope credit: same source span + same meme -> max, never a sum. */
TEST(FrameMemeSet, SameSourceSameMemeTakesMaxNotSum) {
  const auto a = setOf(2, 0, {hit("meme_x", 0.6, 0.9, 10, 20, "env/1")});
  const auto b = setOf(2, 0, {hit("meme_x", 0.5, 0.8, 10, 20, "env/1")});
  const auto fused = fuseMemeSets({a, b});
  ASSERT_EQ(fused.size(), 1u);
  EXPECT_NEAR(fused.hits[0].weight, 0.6, 1e-9);  /* not 1.1 and not 0.55 */
  EXPECT_EQ(fused.hits[0].memeId, "meme_x");

  /* different sources (different spans) are allowed to carry separate mass,
     but the meme is still one meme in the graph window. */
  const auto c = setOf(3, 0, {hit("meme_y", 0.6, 1.0, 0, 10, "env/1"),
                              hit("meme_y", 0.5, 1.0, 20, 30, "asr/2")});
  const auto fused2 = fuseMemeSets({c});
  EXPECT_EQ(memeSetGraphWindow(fused2).size(), 1u);  /* union in meme space */
  EXPECT_EQ(fused2.size(), 2u);                       /* provenance kept */
  EXPECT_LE(fused2.partitionOfUnity(), 1.0 + 1e-9);
}

/* (d) alias normalisation happens before the merge. */
TEST(FrameMemeSet, AliasNormalisationBeforeMerge) {
  std::unordered_map<std::string, std::string> aliases{
      {"alias_a", "meme_canon"}, {"alias_b", "meme_canon"},
      {"chain_a", "chain_b"}, {"chain_b", "chain_c"}};
  EXPECT_EQ(canonicalMemeId(" alias_a ", &aliases), "meme_canon");
  EXPECT_EQ(canonicalMemeId("chain_a", &aliases), "chain_c");
  EXPECT_EQ(canonicalMemeId("unknown", &aliases), "unknown");
  EXPECT_EQ(canonicalMemeId("  padded  ", nullptr), "padded");
  /* cycle-safe: repeated canonicalisation converges to one stable id. */
  std::unordered_map<std::string, std::string> cyc{{"x", "y"}, {"y", "x"}};
  const std::string one = canonicalMemeId("x", &cyc);
  const std::string two = canonicalMemeId("x", &cyc);
  EXPECT_FALSE(one.empty());
  EXPECT_EQ(one, two);

  FusionOptions opt;
  opt.aliases = &aliases;
  const auto a = setOf(5, 0, {hit("alias_a", 0.7, 1.0, 0, 4, "env/1")});
  const auto b = setOf(5, 0, {hit("alias_b", 0.2, 1.0, 0, 4, "env/1")});
  const auto fused = fuseMemeSets({a, b}, opt);
  ASSERT_EQ(fused.size(), 1u);
  EXPECT_EQ(fused.hits[0].memeId, "meme_canon");
  EXPECT_NEAR(fused.hits[0].weight, 0.7, 1e-9);  /* same span -> max */
}

/* (e) empty and one-element sets are safe everywhere. */
TEST(FrameMemeSet, EmptyAndSingleElementAreSafe) {
  EXPECT_TRUE(fuseMemeSets({}).empty());
  EXPECT_TRUE(fuseMemeSets({FrameMemeSet{}}).empty());
  EXPECT_DOUBLE_EQ(FrameMemeSet{}.partitionOfUnity(), 0.0);

  const auto one = setOf(9, 42, {hit("solo", 0.4, 0.5, 3, 9, "env/1")});
  const auto fused = fuseMemeSets({one});
  ASSERT_EQ(fused.size(), 1u);
  EXPECT_EQ(fused.hits[0].memeId, "solo");
  EXPECT_NEAR(fused.hits[0].weight, 0.4, 1e-9);
  EXPECT_TRUE(memeSetToUnitQuery(FrameMemeSet{}, 8).empty());
  EXPECT_TRUE(memeSetToUnitQuery(one, 0).empty());

  /* sanitisation: empty id, NaN weight and non-finite confidence are dropped */
  FrameMemeSet dirty;
  dirty.hits = {hit("", 0.5, 1.0, 0, 1, "env/1"),
                hit("nan_weight", std::nan(""), 1.0, 1, 2, "env/1"),
                hit("nan_conf", 0.5, std::nan(""), 2, 3, "env/1"),
                hit("good", 0.5, 0.5, 3, 4, "env/1")};
  const auto clean = fuseMemeSets({dirty});
  ASSERT_EQ(clean.size(), 1u);
  EXPECT_EQ(clean.hits[0].memeId, "good");

  ExtractorRegistry registry;
  EXPECT_EQ(registry.size(), 0u);
  EXPECT_EQ(registry.find("missing"), nullptr);
  EXPECT_TRUE(registry.list().empty());
}

/* (f) memeSetToUnitQuery: one row per hit, `dim` floats per row, deterministic. */
TEST(FrameMemeSet, UnitQueryShapeMatchesHitsAndDim) {
  FrameMemeSet s;
  s.hits = {hit("q1", 0.9, 0.8, 0, 4, "env/1"),
            hit("q2", 0.5, 0.6, 4, 8, "env/1"),
            hit("q3", 0.3, 0.9, 8, 12, "env/1")};
  const std::size_t dim = 16;
  const auto rows = memeSetToUnitQuery(s, dim);
  ASSERT_EQ(rows.size(), s.size());
  ASSERT_EQ(rows.size(), 3u);
  for (const auto &row : rows) {
    ASSERT_EQ(row.size(), dim);
    double norm2 = 0.0;
    for (float v : row) {
      EXPECT_TRUE(std::isfinite(v));
      norm2 += static_cast<double>(v) * v;
    }
    EXPECT_LE(std::sqrt(norm2), 1.0 + 1e-6);  /* scaled by w*c in [0,1] */
  }
  const auto again = memeSetToUnitQuery(s, dim);
  ASSERT_EQ(again.size(), rows.size());
  for (std::size_t i = 0; i < rows.size(); ++i)
    for (std::size_t j = 0; j < dim; ++j) EXPECT_FLOAT_EQ(rows[i][j], again[i][j]);
  /* spans disambiguate the same meme id -> still one row per hit */
  FrameMemeSet dup;
  dup.hits = {hit("same", 0.5, 1.0, 0, 4, "env/1"),
              hit("same", 0.4, 1.0, 4, 8, "env/1")};
  EXPECT_EQ(memeSetToUnitQuery(dup, 8).size(), 2u);
}

/* extractor registry: register/find/list are usable and duplicates are refused. */
TEST(FrameMemeSet, ExtractorRegistryRegisterFindList) {
  ExtractorRegistry registry;
  auto a = std::make_shared<FakeExtractor>("env/1", "image", "meme_visual");
  auto b = std::make_shared<FakeExtractor>("asr/2", "audio", "meme_speech");
  EXPECT_TRUE(registry.registerExtractor(a));
  EXPECT_TRUE(registry.registerExtractor(b));
  EXPECT_FALSE(registry.registerExtractor(a));  /* duplicate id */
  EXPECT_FALSE(registry.registerExtractor(nullptr));
  EXPECT_EQ(registry.size(), 2u);
  const auto ids = registry.list();
  ASSERT_EQ(ids.size(), 2u);
  EXPECT_EQ(ids[0], "asr/2");  /* sorted */
  EXPECT_EQ(ids[1], "env/1");
  ASSERT_NE(registry.find("env/1"), nullptr);
  EXPECT_EQ(registry.find("env/1")->modality(), "image");
  const float signal[4] = {0.1f, 0.2f, 0.3f, 0.4f};
  const auto extracted = registry.find("asr/2")->extract(signal, 4);
  ASSERT_EQ(extracted.size(), 1u);
  EXPECT_EQ(extracted.hits[0].memeId, "meme_speech");
  EXPECT_NEAR(extracted.hits[0].weight, 1.0, 1e-12);
  EXPECT_EQ(registry.find("missing"), nullptr);
}
