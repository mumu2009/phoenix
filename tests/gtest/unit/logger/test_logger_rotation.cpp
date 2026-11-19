/* Unit tests for the v10.2 debug-log rotation policy.
 *
 * The debug log used to be opened in append mode with no cap and grew without
 * bound (37.8 GB observed).  LoggerCXX now rotates to "<file>.1" (one old file)
 * once the configured cap is reached.  The decision is a pure function so the
 * policy can be pinned without creating multi-GB files:
 *   phoenix::logging::shouldRotateDebugLog(currentBytes, maxBytes)
 *
 * File-system rotation itself (rename/reopen) stays inside LoggerCXX::log(),
 * under the logger mutex, and is exercised by the live/soak runs.
 */
#include "loggerCXXH.hpp"

#include <gtest/gtest.h>

#include <cstdint>

namespace {

constexpr std::uint64_t kMB = 1024ULL * 1024ULL;
constexpr std::uint64_t kDefaultCap = 512ULL * kMB; /* logging.debugMaxMB */

}  // namespace

TEST(LoggerRotationTest, DefaultCapIs512MB) {
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(0, kDefaultCap));
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(kDefaultCap - 1, kDefaultCap));
  EXPECT_TRUE(phoenix::logging::shouldRotateDebugLog(kDefaultCap, kDefaultCap));
}

TEST(LoggerRotationTest, ZeroCapDisablesRotation) {
  /* Legacy unbounded behaviour must stay reachable for debugging sessions. */
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(0, 0));
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(1, 0));
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(UINT64_MAX, 0));
}

TEST(LoggerRotationTest, RotatesAtAndAboveCap) {
  const std::uint64_t cap = 1ULL * kMB;
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(0, cap));
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(cap / 2, cap));
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(cap - 1, cap));
  EXPECT_TRUE(phoenix::logging::shouldRotateDebugLog(cap, cap));
  EXPECT_TRUE(phoenix::logging::shouldRotateDebugLog(cap + 1, cap));
  EXPECT_TRUE(phoenix::logging::shouldRotateDebugLog(UINT64_MAX, cap));
}

TEST(LoggerRotationTest, TinyCapBoundaries) {
  /* Env override for a window can be as small as 1 MB; logic must not assume
     a large cap and must behave for a 1-byte cap too. */
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(0, 1));
  EXPECT_TRUE(phoenix::logging::shouldRotateDebugLog(1, 1));
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(0, 2));
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(1, 2));
  EXPECT_TRUE(phoenix::logging::shouldRotateDebugLog(2, 2));
}

TEST(LoggerRotationTest, IsOverflowFreeNearUint64Max) {
  /* The implementation compares only; it must never compute current+incoming,
     so saturated counters are handled deterministically:
       current < max  -> false (still below the cap)
       current >= max -> true  */
  EXPECT_TRUE(phoenix::logging::shouldRotateDebugLog(UINT64_MAX, UINT64_MAX));
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(UINT64_MAX - 1, UINT64_MAX));
  EXPECT_FALSE(phoenix::logging::shouldRotateDebugLog(0, UINT64_MAX));
  EXPECT_TRUE(phoenix::logging::shouldRotateDebugLog(UINT64_MAX, UINT64_MAX - 1));
  EXPECT_TRUE(phoenix::logging::shouldRotateDebugLog(UINT64_MAX - 1, UINT64_MAX - 2));
}
