/* Unit tests for the v10.2 context_units soft-position contract.
 *
 * Scope:
 *   1. poolUnitRowsToSoftPositions: block-mean pooling N rows -> K positions
 *      (partition over rows; K >= N returns the rows unchanged).
 *   2. unitSoftPositionsForRows: width policy — n_embd rows (matrix artifacts)
 *      are packed to kNembd positions; 128-d A4 rows are DROPPED by default
 *      (no 128->n_embd projector ships yet) and only included when sendOther.
 *   3. unitSoftPositionBudget: slotCtx - promptTokens - genReserve, floored at 0.
 *   4. shouldRouteUnitsToSplit: /phx/generate is used when either the profile
 *      enabled llamaUseSplitBackend or splitWhenUnits is on with units present.
 */
#include "inference_unit_pipeline.hpp"

#include <gtest/gtest.h>

#include <cmath>
#include <vector>

using phoenix::inference::poolUnitRowsToSoftPositions;
using phoenix::inference::shouldRouteUnitsToSplit;
using phoenix::inference::unitSoftPositionBudget;
using phoenix::inference::unitSoftPositionsForRows;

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
  // 128-d A4 rows are dropped unless io.decomp.send128 is on.
  EXPECT_EQ(unitSoftPositionsForRows(120, 128, 4096, 16, 16, false), 0);
  EXPECT_EQ(unitSoftPositionsForRows(120, 128, 4096, 16, 16, true), 16);
  EXPECT_EQ(unitSoftPositionsForRows(0, 4096, 4096, 16, 16, false), 0);
}

TEST(UnitSoftPositionsTest, BudgetIsSlotMinusPromptMinusReserve) {
  EXPECT_EQ(unitSoftPositionBudget(682, 200, 200), 282);
  EXPECT_EQ(unitSoftPositionBudget(682, 500, 200), 0);   // no room
  EXPECT_EQ(unitSoftPositionBudget(682, 682, 64), 0);
  EXPECT_EQ(unitSoftPositionBudget(2048, 100, 256), 1692);
}

TEST(UnitSoftPositionsTest, SplitRoutingRule) {
  EXPECT_TRUE(shouldRouteUnitsToSplit(true, false, false));   // profile split on
  EXPECT_FALSE(shouldRouteUnitsToSplit(false, false, true));  // flag off
  EXPECT_TRUE(shouldRouteUnitsToSplit(false, true, true));    // units force split
  EXPECT_FALSE(shouldRouteUnitsToSplit(false, true, false));  // no units
}
