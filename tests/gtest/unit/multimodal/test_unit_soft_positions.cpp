/* Unit tests for the v10.2/v10.3 context_units soft-position contract.
 *
 * Scope:
 *   1. poolUnitRowsToSoftPositions: block-mean pooling N rows -> K positions
 *      (partition over rows; K >= N returns the rows unchanged).
 *   2. unitWidthAction / unitSoftPositionsForRows: width policy - n_embd rows
 *      (matrix artifacts) are packed to kNembd positions; 128-d A4 rows are
 *      DROPPED unless io.decomp.send128 is on AND the 128->n_embd projector is
 *      loaded (then they occupy kOther positions).
 *   3. unitSoftPositionBudget: slotCtx - promptTokens - genReserve; returns -1
 *      (NOT 0) for "no room" so callers cannot read it as "unlimited".
 *   4. unitDeliveryGate: a tick that sends positions but whose response proves
 *      context_units_used==0 is a counter line (default) or a hard failure
 *      (io.matrix.requireDelivery=true).
 *   5. unitOptionsHaveRows / shouldRouteUnitsToSplit: the split /phx path is
 *      used when the profile enabled it OR the flag is on AND rows exist.
 *   6. UnitProjector: shape validation + y = P x + b.
 */
#include "inference_unit_pipeline.hpp"

#include <gtest/gtest.h>

#include <cmath>
#include <vector>

using phoenix::inference::applyUnitProjector;
using phoenix::inference::dedupUnitRows;
using phoenix::inference::meanUnitRowNorm;
using phoenix::inference::poolUnitRowsToSoftPositions;
using phoenix::inference::poolUnitRowsWithGist;
using phoenix::inference::scaleUnitRowsToNorm;
using phoenix::inference::shouldRouteUnitsToSplit;
using phoenix::inference::unitBudgetHasRoom;
using phoenix::inference::unitDeliveryGate;
using phoenix::inference::unitOptionsHaveRows;
using phoenix::inference::unitProjectorShapeOk;
using phoenix::inference::unitSoftPositionBudget;
using phoenix::inference::unitSoftPositionsForRows;
using phoenix::inference::unitWidthAction;
using phoenix::inference::UnitDeliveryGate;
using phoenix::inference::UnitProjector;
using phoenix::inference::UnitWidthAction;

namespace {

std::vector<std::vector<float>> makeRows(std::size_t n, std::size_t dim,
                                         float base) {
  std::vector<std::vector<float>> rows;
  for (std::size_t i = 0; i < n; ++i) {
    std::vector<float> r(dim, base + (float)i);
    rows.push_back(std::move(r));
  }
  return rows;
}

}  // namespace

TEST(UnitSoftPositionsTest, PoolsBlocksToPartitionOfUnity) {
  // 120 rows -> 8 positions, each the mean of a 15-row block (0..14 => 7.0).
  const auto rows = makeRows(120, 4, 0.0f);
  const auto pooled = poolUnitRowsToSoftPositions(rows, 8);
  ASSERT_EQ(pooled.size(), 8u);
  for (std::size_t k = 0; k < pooled.size(); ++k) {
    ASSERT_EQ(pooled[k].size(), 4u);
    const float expect = 15.0f * (float)k + 7.0f;  // block k covers 15k..15k+14
    for (float v : pooled[k]) EXPECT_FLOAT_EQ(v, expect);
  }
}

TEST(UnitSoftPositionsTest, KAtLeastRowCountKeepsRows) {
  const auto rows = makeRows(5, 3, 2.0f);
  const auto pooled = poolUnitRowsToSoftPositions(rows, 16);
  ASSERT_EQ(pooled.size(), 5u);
  EXPECT_FLOAT_EQ(pooled[4][0], 6.0f);
}

TEST(UnitSoftPositionsTest, EmptyPoolingIsEmpty) {
  EXPECT_TRUE(poolUnitRowsToSoftPositions({}, 16).empty());
  EXPECT_TRUE(poolUnitRowsToSoftPositions(makeRows(4, 2, 0.0f), 0).empty());
}

TEST(UnitSoftPositionsTest, WidthPolicyPacksNEmbdAndDrops128ByDefault) {
  // 120 matrix rows (n_embd wide) pool to at most 16 positions.
  EXPECT_EQ(unitSoftPositionsForRows(120, 4096, 4096, 16, 16, false), 16);
  EXPECT_EQ(unitSoftPositionsForRows(4, 4096, 4096, 16, 16, false), 4);
  // 128-d A4 rows are dropped unless io.decomp.send128 is on ...
  EXPECT_EQ(unitSoftPositionsForRows(120, 128, 4096, 16, 16, false), 0);
  // ... and even then only when the 128->n_embd projector is loaded.  Sending
  // raw 128-d rows would only make the server count context_units_skipped.
  EXPECT_EQ(unitSoftPositionsForRows(120, 128, 4096, 16, 16, true), 0);
  EXPECT_EQ(unitSoftPositionsForRows(120, 128, 4096, 16, 16, true, true), 16);
  EXPECT_EQ(unitSoftPositionsForRows(0, 4096, 4096, 16, 16, false), 0);
}

TEST(UnitSoftPositionsTest, WidthActionTriState) {
  // Keep: exact model width, regardless of the flags.
  EXPECT_EQ(unitWidthAction(4096, 4096, false, false), UnitWidthAction::Keep);
  EXPECT_EQ(unitWidthAction(4096, 4096, true, true), UnitWidthAction::Keep);
  // Drop: foreign width with the flag off.
  EXPECT_EQ(unitWidthAction(128, 4096, false, true), UnitWidthAction::Drop);
  // Drop: flag on but no projector -> never ship unprojectable rows.
  EXPECT_EQ(unitWidthAction(128, 4096, true, false), UnitWidthAction::Drop);
  // Project: flag on + projector ready.
  EXPECT_EQ(unitWidthAction(128, 4096, true, true), UnitWidthAction::Project);
  // Degenerate widths are always dropped.
  EXPECT_EQ(unitWidthAction(0, 4096, true, true), UnitWidthAction::Drop);
  EXPECT_EQ(unitWidthAction(128, 0, true, true), UnitWidthAction::Drop);
}

TEST(UnitSoftPositionsTest, BudgetIsSlotMinusPromptMinusReserve) {
  EXPECT_EQ(unitSoftPositionBudget(682, 200, 200), 282);
  EXPECT_EQ(unitSoftPositionBudget(2048, 100, 256), 1692);
  // "No room" is -1, not 0: callers used to read 0 as "unlimited" and sent
  // over-budget payloads (server 500 -> silent /completion fallback).
  EXPECT_EQ(unitSoftPositionBudget(682, 500, 200), -1);
  EXPECT_EQ(unitSoftPositionBudget(682, 682, 64), -1);
  EXPECT_EQ(unitSoftPositionBudget(682, 600, 82), -1);  // exactly zero room
  EXPECT_FALSE(unitBudgetHasRoom(-1));
  EXPECT_FALSE(unitBudgetHasRoom(0));
  EXPECT_TRUE(unitBudgetHasRoom(1));
}

TEST(UnitSoftPositionsTest, DeliveryGateCounterAndFailModes) {
  // Nothing sent -> gate is off even if the response says used=0.
  EXPECT_EQ(unitDeliveryGate(true, 0, 0), UnitDeliveryGate::Off);
  // Rows consumed -> off.
  EXPECT_EQ(unitDeliveryGate(true, 16, 16), UnitDeliveryGate::Off);
  EXPECT_EQ(unitDeliveryGate(false, 16, 16), UnitDeliveryGate::Off);
  // Rows prepared but none consumed -> default logs, opt-in fails loudly.
  EXPECT_EQ(unitDeliveryGate(false, 16, 0), UnitDeliveryGate::Counter);
  EXPECT_EQ(unitDeliveryGate(true, 16, 0), UnitDeliveryGate::Fail);
  // Missing context_units_used is coded -1 by the client -> also a miss.
  EXPECT_EQ(unitDeliveryGate(true, 16, -1), UnitDeliveryGate::Fail);
  EXPECT_EQ(unitDeliveryGate(false, 16, -1), UnitDeliveryGate::Counter);
}

TEST(UnitSoftPositionsTest, UnitOptionsHaveRowsOnlyCountsRealRows) {
  nlohmann::json opts = nlohmann::json::object();
  EXPECT_FALSE(unitOptionsHaveRows(opts));
  // Text-only packets (tool feedback / concept notes) are units but no rows.
  opts["context_units"] = nlohmann::json::array(
      {nlohmann::json{{"modality", "text"}, {"content", "hi"}}});
  EXPECT_FALSE(unitOptionsHaveRows(opts));
  // A packet with rows is what the split path is for.
  opts["context_units"].push_back(
      nlohmann::json{{"modality", "unit"}, {"rows", {{1.f, 2.f}}}});
  EXPECT_TRUE(unitOptionsHaveRows(opts));
  // memory_units / gnn_units count too.
  nlohmann::json gnn = nlohmann::json::object();
  gnn["gnn_units"] = nlohmann::json::array(
      {nlohmann::json{{"rows", {{3.f}}}}});
  EXPECT_TRUE(unitOptionsHaveRows(gnn));
}

TEST(UnitSoftPositionsTest, SplitRoutingRule) {
  EXPECT_TRUE(shouldRouteUnitsToSplit(true, false, false));   // profile split on
  EXPECT_FALSE(shouldRouteUnitsToSplit(false, false, true));  // flag off
  EXPECT_TRUE(shouldRouteUnitsToSplit(false, true, true));    // units force split
  EXPECT_FALSE(shouldRouteUnitsToSplit(false, true, false));  // no units
}

TEST(UnitSoftPositionsTest, ProjectorShapeAndApply) {
  EXPECT_TRUE(unitProjectorShapeOk(2, 3, 6, 3));
  EXPECT_FALSE(unitProjectorShapeOk(0, 3, 6, 3));
  EXPECT_FALSE(unitProjectorShapeOk(2, 3, 5, 3));
  EXPECT_FALSE(unitProjectorShapeOk(2, 3, 6, 2));

  UnitProjector p;
  EXPECT_FALSE(p.ready());
  p.inDim = 2;
  p.outDim = 3;
  p.w = {1.f, 0.f,   // y0 = x0
         0.f, 1.f,   // y1 = x1
         1.f, 1.f};  // y2 = x0 + x1
  p.bias = {0.5f, -0.5f, 2.f};
  EXPECT_TRUE(p.ready());
  const auto y = applyUnitProjector(p, {2.f, 3.f});
  ASSERT_EQ(y.size(), 3u);
  EXPECT_FLOAT_EQ(y[0], 2.5f);
  EXPECT_FLOAT_EQ(y[1], 2.5f);
  EXPECT_FLOAT_EQ(y[2], 7.f);
  // Wrong-width input yields no rows (never garbage).
  EXPECT_TRUE(applyUnitProjector(p, {1.f}).empty());
  // Not-ready projector yields no rows.
  UnitProjector empty;
  EXPECT_TRUE(applyUnitProjector(empty, {1.f, 2.f}).empty());
}

TEST(UnitSoftPositionsTest, RowNormCalibrationScalesToTokenEmbeddingNorm) {
  // sigtrace: rows arrive at norm ~24.6, llama token embeddings at ~0.55.
  std::vector<std::vector<float>> rows = {{3.f, 4.f}, {0.f, 2.f}};
  EXPECT_NEAR(meanUnitRowNorm(rows), 3.5, 1e-5);  // (5 + 2) / 2
  const std::size_t scaled = scaleUnitRowsToNorm(rows, 0.55f);
  EXPECT_EQ(scaled, 2u);
  EXPECT_NEAR(meanUnitRowNorm(rows), 0.55, 1e-5);
  // Direction is preserved (3-4-5 and 0-1 unit vectors).
  EXPECT_NEAR(rows[0][0], 0.33f, 1e-4);
  EXPECT_NEAR(rows[0][1], 0.44f, 1e-4);
  EXPECT_NEAR(rows[1][0], 0.0f, 1e-6);
  EXPECT_NEAR(rows[1][1], 0.55f, 1e-5);
  // target<=0 disables; zero rows are never amplified.
  auto untouched = rows;
  EXPECT_EQ(scaleUnitRowsToNorm(untouched, 0.f), 0u);
  EXPECT_FLOAT_EQ(untouched[0][0], rows[0][0]);
  std::vector<std::vector<float>> zeroRows = {{0.f, 0.f}};
  EXPECT_EQ(scaleUnitRowsToNorm(zeroRows, 0.55f), 0u);
  EXPECT_FLOAT_EQ(zeroRows[0][0], 0.f);
}

TEST(UnitSoftPositionsTest, DedupDropsNearDuplicatesKeepFirst) {
  std::vector<std::vector<float>> rows = {
      {1.f, 0.f}, {1.f, 0.f}, {0.f, 1.f}, {0.9f, 0.1f}, {2.f, 2.f}};
  // cos({1,0},{1,0}) = 1 > .99 -> drop; cos({1,0},{0.9,0.1}) ~ .994 -> drop;
  // cos({1,0},{2,2}) and cos({0,1},{2,2}) are .707 -> keep.
  const std::size_t dropped = dedupUnitRows(rows, 0.99f);
  EXPECT_EQ(dropped, 2u);
  ASSERT_EQ(rows.size(), 3u);
  EXPECT_FLOAT_EQ(rows[0][0], 1.f);
  EXPECT_FLOAT_EQ(rows[1][0], 0.f);
  EXPECT_FLOAT_EQ(rows[2][0], 2.f);
  // Disabled threshold is a no-op.
  std::vector<std::vector<float>> same = {{1.f}, {1.f}};
  EXPECT_EQ(dedupUnitRows(same, 0.f), 0u);
  EXPECT_EQ(same.size(), 2u);
}

TEST(UnitSoftPositionsTest, GistPoolingIsOneGistPlusDetail) {
  // 40 rows, K=8 -> position 0 = mean of all rows, 7 detail block means.
  const auto rows = makeRows(40, 2, 0.0f);  // row i = (i, i)
  const auto pooled = poolUnitRowsWithGist(rows, 8);
  ASSERT_EQ(pooled.size(), 8u);
  EXPECT_FLOAT_EQ(pooled[0][0], 19.5f);  // gist = mean 0..39
  EXPECT_FLOAT_EQ(pooled[0][1], 19.5f);
  // Detail positions are the 7 block means of the same rows.
  const auto detail = poolUnitRowsToSoftPositions(rows, 7);
  ASSERT_EQ(detail.size(), 7u);
  for (std::size_t i = 0; i < detail.size(); ++i)
    EXPECT_FLOAT_EQ(pooled[i + 1][0], detail[i][0]);
  // K=1 is the gist only; K>=rows keeps the rows.
  ASSERT_EQ(poolUnitRowsWithGist(rows, 1).size(), 1u);
  EXPECT_FLOAT_EQ(poolUnitRowsWithGist(rows, 1)[0][0], 19.5f);
  EXPECT_EQ(poolUnitRowsWithGist(rows, 64).size(), 40u);
  EXPECT_TRUE(poolUnitRowsWithGist({}, 8).empty());
}

