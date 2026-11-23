/* test_corpus_dedupe_unit.cpp - unit tests for corpus_dedupe.hpp.

   Pins the v10.1 corpus/turn de-duplication fix (commit 23a86d3, doc
   pad_and_corpus_fix.md): seedGnnGraphFromRobotsCorpus() used to re-ingest the
   same robots unit every heartbeat (51.6 ingests/min).  Identity is CONTENT
   (file + text), never the page index, and the cursor advances even when every
   unit of the page is a duplicate, so a re-scan always terminates.

   Header-only: unit keys, the corpus fingerprint, the bounded FIFO key set and
   the per-page decision.  No file system, no runtime. */
#include <gtest/gtest.h>

#include <string>
#include <vector>

#include "corpus_dedupe.hpp"

namespace cd = phoenix::corpus;

TEST(CorpusDedupe, FnvHexIsStableAndFixedWidth) {
  EXPECT_EQ(cd::fnv1a64(""), 1469598103934665603ull);
  EXPECT_EQ(cd::fnv1a64("abc"), cd::fnv1a64("abc"));
  const std::string hex = cd::fnv1a64Hex("abc");
  EXPECT_EQ(hex.size(), 16u);
  EXPECT_EQ(hex, cd::fnv1a64Hex("abc"));
  EXPECT_NE(hex, cd::fnv1a64Hex("abd"));
}

TEST(CorpusDedupe, UnitKeyIsContentIdentityNotIndex) {
  const std::string a = cd::unitKey("robots/seeds.txt", "same unit text");
  const std::string b = cd::unitKey("robots/seeds.txt", "same unit text");
  EXPECT_EQ(a, b);
  /* Same text in a different file is a different unit. */
  EXPECT_NE(a, cd::unitKey("robots/other.txt", "same unit text"));
  /* Same file, different text is a different unit. */
  EXPECT_NE(a, cd::unitKey("robots/seeds.txt", "different unit text"));
  /* 16 hex chars per half -> 32 chars, so a re-chunk cannot alias. */
  EXPECT_EQ(a.size(), 32u);
}

TEST(CorpusDedupe, FingerprintIsOrderIndependentAndSensitive) {
  cd::CorpusFileStamp f1{"b.txt", 10, 111};
  cd::CorpusFileStamp f2{"a.txt", 20, 222};
  const std::string p1 = cd::corpusFingerprint({f1, f2});
  const std::string p2 = cd::corpusFingerprint({f2, f1});
  EXPECT_EQ(p1, p2); /* sorted by name */

  auto changedSize = f1;
  changedSize.size = 11;
  EXPECT_NE(p1, cd::corpusFingerprint({changedSize, f2}));

  auto changedMtime = f2;
  changedMtime.mtimeMs = 223;
  EXPECT_NE(p1, cd::corpusFingerprint({f1, changedMtime}));

  EXPECT_EQ(p1, cd::corpusFingerprint({f1, f2}));
  EXPECT_EQ(cd::corpusFingerprint({}).size(), 16u);
}

TEST(CorpusDedupe, StampLookupHandlesMalformedStamps) {
  const nlohmann::json missing = nlohmann::json::object();
  const nlohmann::json notArray = {{"unit_keys", "nope"}};
  const nlohmann::json wrongType = nlohmann::json::array();
  EXPECT_FALSE(cd::stampHasUnitKey(missing, "k"));
  EXPECT_FALSE(cd::stampHasUnitKey(notArray, "k"));
  EXPECT_FALSE(cd::stampHasUnitKey(wrongType, "k"));

  nlohmann::json stamp = {{"unit_keys", {"k1", 7, "k2"}}};
  EXPECT_TRUE(cd::stampHasUnitKey(stamp, "k1"));
  EXPECT_TRUE(cd::stampHasUnitKey(stamp, "k2"));
  EXPECT_FALSE(cd::stampHasUnitKey(stamp, "k3")); /* non-string ignored */
}

TEST(CorpusDedupe, RememberIsIdempotentAndBoundedFifo) {
  nlohmann::json stamp = nlohmann::json::object();
  cd::stampRememberUnitKey(stamp, "a", 3);
  cd::stampRememberUnitKey(stamp, "a", 3); /* idempotent */
  cd::stampRememberUnitKey(stamp, "b", 3);
  cd::stampRememberUnitKey(stamp, "c", 3);
  EXPECT_EQ(stamp["unit_keys"].size(), 3u);
  EXPECT_TRUE(cd::stampHasUnitKey(stamp, "a"));

  /* Fourth key evicts the oldest ("a"), keeping the newest three. */
  cd::stampRememberUnitKey(stamp, "d", 3);
  EXPECT_EQ(stamp["unit_keys"].size(), 3u);
  EXPECT_FALSE(cd::stampHasUnitKey(stamp, "a"));
  EXPECT_TRUE(cd::stampHasUnitKey(stamp, "b"));
  EXPECT_TRUE(cd::stampHasUnitKey(stamp, "c"));
  EXPECT_TRUE(cd::stampHasUnitKey(stamp, "d"));
}

TEST(CorpusDedupe, RememberRepairsNonObjectStamp) {
  nlohmann::json stamp = nlohmann::json::array();
  cd::stampRememberUnitKey(stamp, "x");
  EXPECT_TRUE(stamp.is_object());
  EXPECT_TRUE(cd::stampHasUnitKey(stamp, "x"));
}

TEST(CorpusDedupe, EmptyPageEndsTheCorpusWithoutMovingBackwards) {
  nlohmann::json stamp = nlohmann::json::object();
  const auto plan = cd::planCorpusPage(stamp, {}, /*cursor=*/42, /*maxDocs=*/8);
  EXPECT_TRUE(plan.endOfCorpus);
  EXPECT_EQ(plan.nextCursor, 42);
  EXPECT_EQ(plan.duplicates, 0u);
  EXPECT_TRUE(plan.ingest.empty());
}

TEST(CorpusDedupe, ShortPageMarksEndOfCorpusFullPageDoesNot) {
  nlohmann::json stamp = nlohmann::json::object();
  std::vector<std::string> full{"k0", "k1", "k2", "k3"};
  const auto p1 = cd::planCorpusPage(stamp, full, 0, 4);
  EXPECT_FALSE(p1.endOfCorpus);
  EXPECT_EQ(p1.nextCursor, 4);
  EXPECT_EQ(p1.ingest.size(), 4u);

  std::vector<std::string> shortPage{"k0", "k1"};
  const auto p2 = cd::planCorpusPage(stamp, shortPage, 4, 4);
  EXPECT_TRUE(p2.endOfCorpus);
  EXPECT_EQ(p2.nextCursor, 6);
}

TEST(CorpusDedupe, DuplicatesAreSkippedAndCursorStillAdvances) {
  nlohmann::json stamp = nlohmann::json::object();
  const std::string k0 = cd::unitKey("f", "unit 0");
  const std::string k1 = cd::unitKey("f", "unit 1");
  const std::string k2 = cd::unitKey("f", "unit 2");
  cd::stampRememberUnitKey(stamp, k0);
  cd::stampRememberUnitKey(stamp, k1);

  /* A full page that is entirely already-known (the re-scan case). */
  const std::vector<std::string> page{k0, k1, k0};
  const auto plan = cd::planCorpusPage(stamp, page, /*cursor=*/10, /*maxDocs=*/3);
  EXPECT_EQ(plan.duplicates, 3u);
  EXPECT_TRUE(plan.ingest.empty());
  EXPECT_EQ(plan.nextCursor, 13); /* must advance, or the loop never ends */
  EXPECT_FALSE(plan.endOfCorpus);

  /* A page with one genuinely new unit ingests exactly that index. */
  const std::vector<std::string> page2{k0, k2, k1};
  const auto plan2 = cd::planCorpusPage(stamp, page2, 13, 3);
  ASSERT_EQ(plan2.ingest.size(), 1u);
  EXPECT_EQ(plan2.ingest[0], 1u);
  EXPECT_EQ(plan2.duplicates, 2u);
}

TEST(CorpusDedupe, MaxDocsZeroNeverClaimsEndExceptForAnEmptyPage) {
  nlohmann::json stamp = nlohmann::json::object();
  const auto nonEmpty = cd::planCorpusPage(stamp, {"a", "b"}, 0, 0);
  EXPECT_FALSE(nonEmpty.endOfCorpus);
  const auto empty = cd::planCorpusPage(stamp, {}, 0, 0);
  EXPECT_TRUE(empty.endOfCorpus); /* n == 0 branch */
}
