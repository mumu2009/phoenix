/* test_hint_cache_unit.cpp - unit tests for hint_cache.hpp (v10.1 perf fix 1).

   The A/A harness (tmp/v10.1_fixes/hint_cache_harness.cpp) proves the end-to-end
   -89.4 % model-call drop on a live-ish loop; this file pins the *contract* the
   harness assumes, without the HTTP server:

     * a hit returns the stored string byte-for-byte (no regeneration);
     * the key is (session, conversation hash[, mode]) - sessions never share;
     * TTL is measured in ms and expiry is a miss, not a stale hit;
     * ttl <= 0 disables the cache (store is a no-op, lookup says "disabled");
     * empty hints are never cached (a fallback must be retried);
     * the entry set is bounded and evicts least-recently-used;
     * new user turns invalidate exactly one session;
     * counters account every hit/miss/store/eviction/saved call+token.

   Pure header, no I/O, no gateway. */
#include <gtest/gtest.h>

#include <atomic>
#include <string>
#include <thread>
#include <vector>

#include "hint_cache.hpp"

namespace hc = phoenix::hint;

TEST(HintCache, FnvAndConversationHashAreStable) {
  /* FNV-1a 64 offset basis for the empty string - has to be platform-stable
     because the key is persisted in stats/logs across restarts. */
  EXPECT_EQ(hc::fnv1a64(""), 1469598103934665603ull);
  EXPECT_EQ(hc::fnv1a64("abc"), hc::fnv1a64("abc"));

  const uint64_t a = hc::hashConversation("s1", "the same window");
  EXPECT_EQ(a, hc::hashConversation("s1", "the same window"));
  EXPECT_NE(a, hc::hashConversation("s2", "the same window"));
  EXPECT_NE(a, hc::hashConversation("s1", "a different window"));
  EXPECT_NE(a, hc::hashConversation("s1", "the same window", "chat"));
  /* Two sessions with identical text must never collide.  The v10.1 audit
     found that a raw chain was boundary-ambiguous: fnv("aa") == hashing "a"
     twice, i.e. ("aa","") collided with ("a","a").  hashConversation now
     inserts 0x1f between the fields, so these must differ. */
  EXPECT_NE(hc::hashConversation("aa", ""), hc::hashConversation("a", "a"));
  EXPECT_NE(hc::hashConversation("s", "a"), hc::hashConversation("sa", ""));
  EXPECT_NE(hc::hashConversation("s", "w"), hc::hashConversation("s", "w", "m"));
}

TEST(HintCache, MissStoreHitReturnsIdenticalBytes) {
  hc::HintCache cache(30000, 16);
  const uint64_t h = hc::hashConversation("sess", "conv");

  auto miss = cache.lookup("sess", h, 1000);
  EXPECT_FALSE(miss.hit);
  EXPECT_EQ(miss.reason, "fresh");

  cache.store("sess", h, "A one-sentence hint.", 1000, 42);
  auto hit = cache.lookup("sess", h, 1001);
  ASSERT_TRUE(hit.hit);
  /* Byte-for-byte, including the trailing period and internal spacing. */
  EXPECT_EQ(hit.hint, "A one-sentence hint.");
  EXPECT_EQ(hit.ageMs, 1);
  EXPECT_EQ(hit.savedTokens, 42);

  const auto st = cache.stats();
  EXPECT_EQ(st.hits, 1);
  EXPECT_EQ(st.misses, 1);
  EXPECT_EQ(st.stores, 1);
  EXPECT_EQ(st.savedCalls, 1);
  EXPECT_EQ(st.savedTokens, 42);
}

TEST(HintCache, TtlExpiryIsAMiss) {
  hc::HintCache cache(1000, 8);
  const uint64_t h = hc::hashConversation("s", "w");
  cache.store("s", h, "hint", 5000);

  /* Just inside the window: hit. */
  EXPECT_TRUE(cache.lookup("s", h, 5999).hit);
  /* Exactly at ttl and beyond: expired, never a stale hit. */
  auto at = cache.lookup("s", h, 6000);
  EXPECT_FALSE(at.hit);
  EXPECT_EQ(at.reason, "expired");
  EXPECT_EQ(cache.stats().expired, 1);
  /* The expired entry is gone, so a second lookup is "fresh". */
  EXPECT_EQ(cache.lookup("s", h, 6001).reason, "fresh");
  EXPECT_EQ(cache.size(), 0u);
}

TEST(HintCache, ClockSkewBackwardsExpiresInsteadOfUnderflowing) {
  hc::HintCache cache(30000, 4);
  const uint64_t h = hc::hashConversation("s", "w");
  cache.store("s", h, "hint", /*now=*/10000);
  /* now < storedAt is a negative age; the contract treats it as expired rather
     than letting a huge uint64 age alias into a bogus hit. */
  auto r = cache.lookup("s", h, /*now=*/9000);
  EXPECT_FALSE(r.hit);
  EXPECT_EQ(r.reason, "expired");
}

TEST(HintCache, DisabledCacheStoresNothingAndAlwaysMisses) {
  hc::HintCache cache(0, 8);
  const uint64_t h = hc::hashConversation("s", "w");
  cache.store("s", h, "should not persist");
  EXPECT_EQ(cache.size(), 0u);
  auto r = cache.lookup("s", h);
  EXPECT_FALSE(r.hit);
  EXPECT_EQ(r.reason, "disabled");
  EXPECT_EQ(cache.stats().stores, 0);

  /* Re-enabling with a TTL makes it usable again. */
  cache.setTtlMs(1000);
  cache.store("s", h, "now cached");
  EXPECT_TRUE(cache.lookup("s", h).hit);
}

TEST(HintCache, EmptyHintIsNotCached) {
  hc::HintCache cache(30000, 4);
  const uint64_t h = hc::hashConversation("s", "w");
  cache.store("s", h, "");
  EXPECT_EQ(cache.size(), 0u);
  EXPECT_FALSE(cache.lookup("s", h).hit);
}

TEST(HintCache, SameKeyUpdateDoesNotGrowTheCache) {
  hc::HintCache cache(30000, 4);
  const uint64_t h = hc::hashConversation("s", "w");
  cache.store("s", h, "first", 100);
  cache.store("s", h, "second", 200);
  ASSERT_EQ(cache.size(), 1u);
  auto r = cache.lookup("s", h, 201);
  ASSERT_TRUE(r.hit);
  EXPECT_EQ(r.hint, "second");
  EXPECT_EQ(r.ageMs, 1);
}

TEST(HintCache, LruEvictsOldestBeyondMaxEntries) {
  hc::HintCache cache(30000, 2);
  const uint64_t h1 = hc::hashConversation("s", "one");
  const uint64_t h2 = hc::hashConversation("s", "two");
  const uint64_t h3 = hc::hashConversation("s", "three");
  cache.store("s", h1, "1", 10);
  cache.store("s", h2, "2", 11);
  /* Touch h1 so h2 becomes the LRU victim. */
  EXPECT_TRUE(cache.lookup("s", h1, 12).hit);
  cache.store("s", h3, "3", 13);

  EXPECT_EQ(cache.size(), 2u);
  EXPECT_EQ(cache.stats().evictions, 1);
  EXPECT_TRUE(cache.lookup("s", h1, 14).hit);
  EXPECT_FALSE(cache.lookup("s", h2, 14).hit);
  EXPECT_TRUE(cache.lookup("s", h3, 14).hit);
}

TEST(HintCache, InvalidateSessionDropsOnlyThatSession) {
  hc::HintCache cache(30000, 8);
  const uint64_t h = hc::hashConversation("s", "w");
  cache.store("s", h, "s-hint", 1);
  cache.store("t", hc::hashConversation("t", "w"), "t-hint", 1);
  ASSERT_EQ(cache.size(), 2u);

  EXPECT_TRUE(cache.invalidateSession("s"));
  EXPECT_EQ(cache.size(), 1u);
  EXPECT_FALSE(cache.lookup("s", h, 2).hit);
  EXPECT_TRUE(cache.lookup("t", hc::hashConversation("t", "w"), 2).hit);
  EXPECT_EQ(cache.stats().invalidations, 1);
  /* Unknown session: false, no counter bump. */
  EXPECT_FALSE(cache.invalidateSession("nope"));
  EXPECT_EQ(cache.stats().invalidations, 1);
}

TEST(HintCache, ConcurrentLookupStoreIsSafeAndConsistent) {
  /* The frontend polls from several drogon IO threads; a data race here would
     corrupt the list iterators.  We only require no crash + a bounded size +
     at least one hit per worker after warming. */
  hc::HintCache cache(30000, 64);
  constexpr int kThreads = 4;
  constexpr int kPerThread = 200;
  std::vector<std::thread> threads;
  std::atomic<int> hits{0};
  for (int t = 0; t < kThreads; ++t) {
    threads.emplace_back([&cache, &hits, t]() {
      for (int i = 0; i < kPerThread; ++i) {
        const std::string session = "s" + std::to_string(t % 2);
        const uint64_t h = hc::hashConversation(session, "window-" + std::to_string(i % 7));
        if (cache.lookup(session, h).hit) ++hits;
        cache.store(session, h, "hint-" + std::to_string(i));
      }
    });
  }
  for (auto &th : threads) th.join();

  EXPECT_LE(cache.size(), 64u);
  EXPECT_GT(cache.stats().stores, 0);
  /* After the first pass over the 7 windows every thread has hits. */
  EXPECT_GT(hits.load(), 0);
}
