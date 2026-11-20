/* Pins the ScopedTrainableMemory::bucket field guard (2026-11-20 fix).

   Before the fix, autonomy_stack.cpp wrote bucket.lastBenefitHarmBias through
   hot() OUTSIDE fieldMu; the race sentinel's field probe fired on it once
   under load.  The field is now written/read through the guarded
   setLastBenefitHarmBias()/copyLastBenefitHarmBias() pair.  This test hammers
   that pair (plus concurrent hot() lookups) from several threads.  Without
   the guard this is the two-writer std::string reallocation race that
   corrupts the heap (0xC0000374); with the guard it must complete cleanly.
*/
#include "scoped_trainable_memory.hpp"

#include <gtest/gtest.h>

#include <atomic>
#include <string>
#include <thread>
#include <vector>

namespace {

using phoenix::memory::ScopedTrainableMemory;
using phoenix::memory::makeMissionScope;

}  // namespace

TEST(StmFieldRace, SetterAndGetterRoundTripUnderLock) {
  auto &stm = ScopedTrainableMemory::instance();
  stm.resetForTest();
  const auto scope = makeMissionScope("stm-roundtrip");
  stm.setLastBenefitHarmBias(scope, "{\"v\":1}");
  EXPECT_EQ(stm.copyLastBenefitHarmBias(scope), "{\"v\":1}");
  stm.setLastBenefitHarmBias(scope, "{\"v\":2}");
  EXPECT_EQ(stm.copyLastBenefitHarmBias(scope), "{\"v\":2}");
  stm.resetForTest();
}

TEST(StmFieldRace, ConcurrentHotAndFieldWritesAreGuarded) {
  auto &stm = ScopedTrainableMemory::instance();
  stm.resetForTest();
  const auto scope = makeMissionScope("stm-race");

  std::atomic<int> bad{0};
  std::atomic<int> reads{0};
  std::vector<std::thread> threads;

  /* 4 concurrent writers of the same bucket field ... */
  for (int w = 0; w < 4; ++w) {
    threads.emplace_back([&, w]() {
      for (int i = 0; i < 1500; ++i) {
        stm.setLastBenefitHarmBias(scope, std::to_string(w * 10000 + i));
      }
    });
  }
  /* ... 2 concurrent readers through the guarded copy ... */
  for (int r = 0; r < 2; ++r) {
    threads.emplace_back([&]() {
      for (int i = 0; i < 1500; ++i) {
        const std::string v = stm.copyLastBenefitHarmBias(scope);
        if (v.empty()) {
          ++bad;
          continue;
        }
        try {
          (void)std::stol(v);
          ++reads;
        } catch (...) {
          ++bad;
        }
      }
    });
  }
  /* ... and 2 threads concurrently taking hot() references for the same
     scope (the old call site's pattern). */
  for (int h = 0; h < 2; ++h) {
    threads.emplace_back([&]() {
      for (int i = 0; i < 1500; ++i) {
        auto &bucket = stm.hot(scope);
        (void)bucket;
      }
    });
  }

  for (auto &t : threads) t.join();

  EXPECT_EQ(bad.load(), 0);
  EXPECT_GT(reads.load(), 0);
  /* The field still holds one intact value (no torn/empty string). */
  EXPECT_FALSE(stm.copyLastBenefitHarmBias(scope).empty());
  stm.resetForTest();
}
