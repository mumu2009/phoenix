// v10.4 LoggerCXX volume-policy tests (pure functions in logging_policy.hpp).

#include <gtest/gtest.h>

#include "logging_policy.hpp"

namespace {

using namespace phoenix::logging;

TEST(LoggingPolicy, ClampSampleRate) {
  EXPECT_DOUBLE_EQ(0.0, clampSampleRate(-1.0));
  EXPECT_DOUBLE_EQ(0.0, clampSampleRate(0.0));
  EXPECT_DOUBLE_EQ(0.25, clampSampleRate(0.25));
  EXPECT_DOUBLE_EQ(1.0, clampSampleRate(1.0));
  EXPECT_DOUBLE_EQ(1.0, clampSampleRate(7.5));
}

TEST(LoggingPolicy, SampleDivisorAndDeterministicDecimation) {
  EXPECT_EQ(1u, sampleDivisor(1.0));
  EXPECT_EQ(10u, sampleDivisor(0.1));
  EXPECT_EQ(4u, sampleDivisor(0.25));
  EXPECT_EQ(0u, sampleDivisor(0.0));

  // rate 1.0 keeps everything
  for (std::uint64_t seq = 1; seq <= 50; ++seq) {
    EXPECT_TRUE(shouldEmitSample(seq, 1.0)) << seq;
  }
  // rate 0.1 keeps every 10th
  for (std::uint64_t seq = 1; seq <= 50; ++seq) {
    EXPECT_EQ((seq % 10) == 0, shouldEmitSample(seq, 0.1)) << seq;
  }
  // rate 0 drops everything
  for (std::uint64_t seq = 1; seq <= 5; ++seq) {
    EXPECT_FALSE(shouldEmitSample(seq, 0.0)) << seq;
  }
}

TEST(LoggingPolicy, VerboseTagMatching) {
  const std::string tags = defaultVerboseTags();
  EXPECT_TRUE(matchesVerboseTag("kv put ns=kvm key=abc", tags));
  EXPECT_TRUE(matchesVerboseTag("kv get ns=kvm key=abc", tags));
  EXPECT_TRUE(matchesVerboseTag("db infer cache hit key=x", tags));
  EXPECT_TRUE(matchesVerboseTag("[io-matrix] queued key=abc", tags));
  EXPECT_TRUE(matchesVerboseTag("[MISSION-GENOME] child mutated", tags));
  EXPECT_FALSE(matchesVerboseTag("mission report completed", tags));
  EXPECT_FALSE(matchesVerboseTag("llama text_path=completion", tags));
  EXPECT_FALSE(matchesVerboseTag("kv put", ""));
}

TEST(LoggingPolicy, SplitTagList) {
  const auto tags = splitTagList("a, b ,,c");
  ASSERT_EQ(3u, tags.size());
  EXPECT_EQ("a", tags[0]);
  EXPECT_EQ(" b ", tags[1]);
  EXPECT_EQ("c", tags[2]);
  EXPECT_TRUE(splitTagList("").empty());
}

TEST(LoggingPolicy, SaneDefaultsCutVolumeButKeepRateAtOne) {
  // Main sink keeps everything by default (no silent global sampling) ...
  EXPECT_DOUBLE_EQ(1.0, defaultDebugSampleRate());
  // ... while the demoted firehose is sampled 1-in-10.
  const double verbose = defaultVerboseSampleRate();
  EXPECT_GT(verbose, 0.0);
  EXPECT_LT(verbose, 1.0);
  EXPECT_EQ(10u, sampleDivisor(verbose));
  // The default demote list covers the measured volume drivers.
  EXPECT_TRUE(matchesVerboseTag("kv put ns=session key=x", defaultVerboseTags()));
  EXPECT_TRUE(matchesVerboseTag("kv get ns=kvm key=y", defaultVerboseTags()));
}

}  // namespace
