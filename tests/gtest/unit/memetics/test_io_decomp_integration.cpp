/* Tests for the v10.1 io-decomp integration (A1/A4/A5, flag-gated).

   Pinned behaviour (all default OFF; legacy byte-identical):
     (a) a SemanticUnit memeSet survives the JSON round-trip (see also
         tests/gtest/unit/multimodal/test_signal_matrix_unit.cpp);
     (b) memeSet -> unit rows fallback emits ONE injection per fused frame and
         the matrix rows path takes precedence when both exist;
     (c) MemeGraph window seeds come from memeSetGraphWindow only when the
         flag is on; the legacy seed list is returned unchanged otherwise;
     (d) flag off -> no memeSet path is taken and legacy JSON has no memeSet key.
*/
#include <gtest/gtest.h>

#include <cstdint>
#include <string>
#include <vector>

#include "inference_unit_pipeline.hpp"
#include "io_decomp_config.hpp"
#include "memetic_frame.hpp"
#include "semantic_unit.hpp"

namespace {

using phoenix::inference::unitQueryFromRows;
using phoenix::inference::unitRowsFromMemeSetFallback;
using phoenix::memetic::FrameMemeSet;
using phoenix::memetic::MemeHit;
using phoenix::memetic::selectGraphWindowSeeds;

MemeHit hit(const std::string &id, double w, double c, std::int64_t begin,
            std::int64_t end, const std::string &extractor) {
  MemeHit h;
  h.memeId = id;
  h.weight = w;
  h.confidence = c;
  h.modality = "audio";
  h.spanBegin = begin;
  h.spanEnd = end;
  h.extractorId = extractor;
  return h;
}

FrameMemeSet makeSet() {
  FrameMemeSet s;
  s.frameIndex = 4;
  s.timeMs = 160;
  s.hits = {hit("meme_a", 0.6, 0.9, 0, 4, "env/1"),
            hit("meme_b", 0.5, 0.8, 4, 8, "asr/2"),
            hit("meme_c", 0.4, 0.7, 8, 12, "env/1")};
  return s;
}

}  // namespace

/* (b) rows path precedence: an existing matrix row set wins, no memeSet work. */
TEST(IoDecompIntegration, RowsPathTakesPrecedenceOverMemeSet) {
  const std::vector<std::vector<float>> rows(2, std::vector<float>(4096, 0.25f));
  std::vector<std::vector<float>> out;
  EXPECT_FALSE(unitRowsFromMemeSetFallback(rows, makeSet(), true, 128, out));
  EXPECT_TRUE(out.empty());  /* helper must not touch outRows */

  /* Through the same conversion the pipeline uses: the rows packet is intact. */
  const auto io = unitQueryFromRows(rows, "image");
  ASSERT_EQ(io.rows.size(), 2u);
  ASSERT_EQ(io.rows[0].size(), 4096u);
}

/* (b) fallback = exactly one packet for the whole fused frame (N rows == hits). */
TEST(IoDecompIntegration, MemeSetFallbackEmitsOneFramePacketOnce) {
  std::vector<std::vector<float>> out;
  ASSERT_TRUE(unitRowsFromMemeSetFallback({}, makeSet(), true, 8, out));
  ASSERT_EQ(out.size(), 3u);  /* one row per hit, NOT hits x extractors */
  for (const auto &row : out) ASSERT_EQ(row.size(), 8u);

  const auto io = unitQueryFromRows(out, "audio");
  EXPECT_EQ(io.rows.size(), 3u);
  EXPECT_EQ(io.rows[0].size(), 8u);

  /* unitQueryDim == 0 must not emit rows (fails open to the legacy path). */
  std::vector<std::vector<float>> zero;
  EXPECT_FALSE(unitRowsFromMemeSetFallback({}, makeSet(), true, 0, zero));
  EXPECT_TRUE(zero.empty());
}

/* (d) flag off: no fallback rows, no memeSet key in legacy serialisation. */
TEST(IoDecompIntegration, FlagOffIsLegacyByteCompatible) {
  std::vector<std::vector<float>> out;
  EXPECT_FALSE(unitRowsFromMemeSetFallback({}, makeSet(), false, 128, out));
  EXPECT_TRUE(out.empty());

  phoenix::multimodal::SemanticUnit unit;
  unit.content = "legacy payload";
  unit.modality = phoenix::multimodal::Modality::Text;
  const nlohmann::json encoded = unit.toJson();
  EXPECT_FALSE(encoded.contains("memeSet"));
  const auto decoded = phoenix::multimodal::SemanticUnit::fromJson(encoded);
  EXPECT_TRUE(decoded.memeSet.empty());
  EXPECT_EQ(decoded.content, "legacy payload");

  /* An old JSON without memeSet still parses. */
  nlohmann::json legacy = nlohmann::json::object();
  legacy["id"] = "abc";
  legacy["unitQuerySequence"] = nlohmann::json::array();
  const auto old = phoenix::multimodal::SemanticUnit::fromJson(legacy);
  EXPECT_TRUE(old.memeSet.empty());
}

/* (c) buildWindow seed selection is flag-gated and weight-filtered. */
TEST(IoDecompIntegration, GraphWindowSeedsAreFlagGated) {
  const std::vector<std::string> fallback{"legacy_one", "legacy_two"};
  const auto set = makeSet();

  const auto on = selectGraphWindowSeeds(fallback, set, true, 0.05, 0);
  ASSERT_EQ(on.size(), 3u);
  EXPECT_EQ(on[0], "meme_a");  /* weight desc */
  EXPECT_EQ(on[1], "meme_b");
  EXPECT_EQ(on[2], "meme_c");

  /* maxIds cap + minWeight filter. */
  const auto capped = selectGraphWindowSeeds(fallback, set, true, 0.45, 1);
  ASSERT_EQ(capped.size(), 1u);
  EXPECT_EQ(capped[0], "meme_a");

  /* Flag off -> the legacy seeds are unchanged. */
  EXPECT_EQ(selectGraphWindowSeeds(fallback, set, false, 0.05, 0), fallback);
  /* Empty set -> legacy seeds unchanged. */
  EXPECT_EQ(selectGraphWindowSeeds(fallback, FrameMemeSet{}, true, 0.05, 0),
            fallback);
  /* All hits below threshold -> legacy seeds unchanged (weightless window). */
  FrameMemeSet weak;
  weak.hits = {hit("tiny", 0.001, 1.0, 0, 1, "env/1")};
  EXPECT_EQ(selectGraphWindowSeeds(fallback, weak, true, 0.05, 0), fallback);
}

/* Config defaults are in code (config file untouched). */
TEST(IoDecompIntegration, ConfigDefaultsAreOffAndDocumented) {
  const auto c = phoenix::io::decomp::defaults();
  EXPECT_FALSE(c.enabled);
  EXPECT_EQ(c.unitQueryDim, 128);
  EXPECT_EQ(c.maxHitsPerFrame, 32);
  EXPECT_DOUBLE_EQ(c.minWeight, 0.05);
  EXPECT_EQ(c.graphRadius, 2);
  EXPECT_TRUE(c.aliasTable.empty());
}
