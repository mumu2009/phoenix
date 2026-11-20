/* Unit tests for the v10.1 signal-matrix wiring.
 *
 * Scope (doc/v10.1/io_signal_matrix_design.md, Lead round):
 *   1. SemanticUnit rows survive serialization (consumer JSON round-trip).
 *   2. Media UnitQueryIO rows are NOT forced through 128-d: a 4096-d matrix
 *      row set survives unitQueryFromRows -> unitQueryIOToJson -> the pipeline
 *      parser (jsonToUnitRows / appendUnitQueryFromJson, i.e. the
 *      inference_unit_pipeline.hpp contract used by 111 -> /phx/generate).
 *   3. matrixContentKey is deterministic and modality/payload scoped.
 *   4. matrixArtifactRows fails open for a missing artifact (legacy path
 *      unchanged when the matrix bridge is off / broken).
 */
#include "external_mixed_modal_io.hpp"
#include "inference_unit_pipeline.hpp"
#include "semantic_unit.hpp"

#include <gtest/gtest.h>

#include <cstdint>
#include <string>
#include <vector>

namespace {

std::vector<std::vector<float>> makeRows(size_t n, size_t d, float base) {
  std::vector<std::vector<float>> rows;
  rows.reserve(n);
  for (size_t r = 0; r < n; ++r) {
    std::vector<float> row(d);
    for (size_t c = 0; c < d; ++c)
      row[c] = base + static_cast<float>(r * 1000 + c);
    rows.push_back(std::move(row));
  }
  return rows;
}

}  // namespace

TEST(SignalMatrixUnitTest, SemanticUnitRowsSurviveSerialization) {
  phoenix::multimodal::SemanticUnit unit;
  unit.modality = phoenix::multimodal::Modality::Image;
  unit.unitQuerySequence = makeRows(3, 4096, 0.25f);

  const nlohmann::json encoded = unit.toJson();
  ASSERT_TRUE(encoded.contains("unitQuerySequence"));
  const auto decoded = phoenix::multimodal::SemanticUnit::fromJson(encoded);
  ASSERT_EQ(decoded.unitQuerySequence.size(), 3u);
  EXPECT_EQ(decoded.unitQuerySequence[0].size(), 4096u);
  EXPECT_FLOAT_EQ(decoded.unitQuerySequence[2][4095], 0.25f + 2 * 1000 + 4095);
}

TEST(SignalMatrixUnitTest, MediaRowsAreNotForcedThrough128) {
  const auto rows = makeRows(4, 4096, 0.5f);
  auto io = phoenix::inference::unitQueryFromRows(rows, "image");
  ASSERT_EQ(io.rows.size(), 4u);
  EXPECT_EQ(io.rows[0].size(), 4096u);

  /* 111 -> opts["context_units"] JSON shape. */
  const auto packetJson = phoenix::inference::unitQueryIOToJson(io);
  EXPECT_EQ(packetJson.value("modality", std::string()), "image");
  ASSERT_TRUE(packetJson.contains("rows"));
  EXPECT_EQ(packetJson["rows"].size(), 4u);
  EXPECT_EQ(packetJson["rows"][0].size(), 4096u);

  /* Pipeline parser (inference_unit_pipeline.hpp:114-137 contract). */
  const auto parsed = phoenix::inference::jsonToUnitRows(packetJson["rows"]);
  ASSERT_EQ(parsed.size(), 4u);
  EXPECT_EQ(parsed[0].size(), 4096u);
  EXPECT_FLOAT_EQ(parsed[1][1], 0.5f + 1000 + 1);

  std::vector<phoenix::inference::UnitQueryIO> dst;
  phoenix::inference::appendUnitQueryFromJson(dst, packetJson);
  ASSERT_EQ(dst.size(), 1u);
  EXPECT_EQ(dst[0].modality, "image");
  ASSERT_EQ(dst[0].rows.size(), 4u);
  EXPECT_EQ(dst[0].rows[3].size(), 4096u);
}

TEST(SignalMatrixUnitTest, ContentKeyIsDeterministicAndScoped) {
  const std::vector<uint8_t> payload = {1, 2, 3, 4, 5, 6};
  const auto a = phoenix::io::matrixContentKey(
      phoenix::io::MixedModalModality::Image, payload);
  const auto b = phoenix::io::matrixContentKey(
      phoenix::io::MixedModalModality::Image, payload);
  const auto audioKey = phoenix::io::matrixContentKey(
      phoenix::io::MixedModalModality::Audio, payload);
  std::vector<uint8_t> other = payload;
  other.back() = 7;
  const auto changed = phoenix::io::matrixContentKey(
      phoenix::io::MixedModalModality::Image, other);
  EXPECT_EQ(a, b);
  EXPECT_NE(a, audioKey);
  EXPECT_NE(a, changed);
  EXPECT_EQ(a.size(), 32u);
}

TEST(SignalMatrixUnitTest, MissingArtifactFailsOpen) {
  std::vector<std::vector<float>> rows;
  int dim = -1;
  EXPECT_FALSE(phoenix::io::matrixArtifactRows("0123456789abcdef0123456789abcdef",
                                               rows, dim));
  EXPECT_TRUE(rows.empty());
  EXPECT_EQ(dim, 0);
}
