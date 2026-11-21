// v10.4 MatrixServiceClient bounded auto-respawn policy tests.
// Pure decision function + injected-clock tracker (no python, no sockets).

#include <gtest/gtest.h>

#include "matrix_respawn_policy.hpp"

namespace {

using phoenix::io::MatrixRespawnConfig;
using phoenix::io::MatrixRespawnDecision;
using phoenix::io::MatrixRespawnTracker;
using phoenix::io::decideMatrixRespawn;
using phoenix::io::matrixRespawnBackoffMs;

TEST(MatrixRespawnPolicy, BackoffScheduleIs5s20s60s) {
  MatrixRespawnConfig cfg;
  EXPECT_EQ(0, matrixRespawnBackoffMs(0, cfg));
  EXPECT_EQ(5000, matrixRespawnBackoffMs(1, cfg));
  EXPECT_EQ(20000, matrixRespawnBackoffMs(2, cfg));
  EXPECT_EQ(60000, matrixRespawnBackoffMs(3, cfg));
  EXPECT_EQ(60000, matrixRespawnBackoffMs(9, cfg));
}

TEST(MatrixRespawnPolicy, NoAttemptBeforeFirstSpawnOrWhenReachable) {
  MatrixRespawnConfig cfg;
  MatrixRespawnDecision d = decideMatrixRespawn(false, false, 0, 0, cfg);
  EXPECT_FALSE(d.attempt);
  EXPECT_EQ(std::string("never-spawned"), std::string(d.reason));

  d = decideMatrixRespawn(true, true, 0, 0, cfg);
  EXPECT_FALSE(d.attempt);
  EXPECT_EQ(std::string("reachable"), std::string(d.reason));
}

TEST(MatrixRespawnPolicy, FirstRespawnIsImmediate) {
  MatrixRespawnConfig cfg;
  MatrixRespawnDecision d = decideMatrixRespawn(true, false, 0, 0, cfg);
  ASSERT_TRUE(d.attempt);
  EXPECT_EQ(1, d.attemptNumber);
  EXPECT_EQ(0, d.requiredWaitMs);
}

TEST(MatrixRespawnPolicy, SecondAttemptWaits5sThen20sThenCap) {
  MatrixRespawnConfig cfg;
  // One prior attempt: must wait 5 s.
  MatrixRespawnDecision d = decideMatrixRespawn(true, false, 1, 4999, cfg);
  EXPECT_FALSE(d.attempt);
  EXPECT_EQ(std::string("backoff-wait"), std::string(d.reason));
  EXPECT_EQ(5000, d.requiredWaitMs);
  d = decideMatrixRespawn(true, false, 1, 5000, cfg);
  ASSERT_TRUE(d.attempt);
  EXPECT_EQ(2, d.attemptNumber);

  // Two prior attempts: must wait 20 s.
  d = decideMatrixRespawn(true, false, 2, 19999, cfg);
  EXPECT_FALSE(d.attempt);
  EXPECT_EQ(20000, d.requiredWaitMs);
  d = decideMatrixRespawn(true, false, 2, 20000, cfg);
  ASSERT_TRUE(d.attempt);
  EXPECT_EQ(3, d.attemptNumber);

  // Three prior attempts: cap reached, even after 60 s.
  d = decideMatrixRespawn(true, false, 3, 600000, cfg);
  EXPECT_FALSE(d.attempt);
  EXPECT_EQ(std::string("attempt-cap"), std::string(d.reason));
}

TEST(MatrixRespawnTracker, InjectedClockDrivesBackoff) {
  std::int64_t now = 1000000;
  MatrixRespawnConfig cfg;
  cfg.backoffMs[0] = 5000;
  cfg.backoffMs[1] = 20000;
  cfg.backoffMs[2] = 60000;
  MatrixRespawnTracker tracker([&now]() { return now; }, cfg);

  // No spawn yet -> no attempt.
  EXPECT_FALSE(tracker.evaluate(false, false).attempt);

  // First failure -> immediate attempt #1.
  MatrixRespawnDecision d = tracker.evaluate(true, false);
  ASSERT_TRUE(d.attempt);
  EXPECT_EQ(1, d.attemptNumber);
  tracker.onAttemptStarted();

  // 4.9 s later -> still backing off.
  now += 4900;
  d = tracker.evaluate(true, false);
  EXPECT_FALSE(d.attempt);
  EXPECT_EQ(std::string("backoff-wait"), std::string(d.reason));

  // 5.0 s later -> attempt #2.
  now += 100;
  d = tracker.evaluate(true, false);
  ASSERT_TRUE(d.attempt);
  EXPECT_EQ(2, d.attemptNumber);
  tracker.onAttemptStarted();

  // 20 s later -> attempt #3.
  now += 20000;
  d = tracker.evaluate(true, false);
  ASSERT_TRUE(d.attempt);
  EXPECT_EQ(3, d.attemptNumber);
  tracker.onAttemptStarted();

  // Cap reached.
  now += 60000;
  d = tracker.evaluate(true, false);
  EXPECT_FALSE(d.attempt);
  EXPECT_EQ(std::string("attempt-cap"), std::string(d.reason));
  EXPECT_EQ(3, tracker.attemptsInWindow());
}

TEST(MatrixRespawnTracker, SuccessfulSpawnResetsLatchAndWindow) {
  std::int64_t now = 0;
  MatrixRespawnConfig cfg;
  MatrixRespawnTracker tracker([&now]() { return now; }, cfg);

  ASSERT_TRUE(tracker.evaluate(true, false).attempt);
  tracker.onAttemptStarted();
  EXPECT_EQ(1, tracker.attemptsInWindow());

  tracker.onSpawnSucceeded();
  EXPECT_EQ(0, tracker.attemptsInWindow());

  // After a successful spawn a later failure may retry immediately again
  // (the 5 s backoff only applies after a failed retry attempt).
  now += 1000;
  MatrixRespawnDecision d = tracker.evaluate(true, false);
  ASSERT_TRUE(d.attempt);
  EXPECT_EQ(1, d.attemptNumber);
}

TEST(MatrixRespawnTracker, WindowRolloverClearsAttemptCap) {
  std::int64_t now = 0;
  MatrixRespawnConfig cfg;
  cfg.windowMs = 10 * 60 * 1000;
  MatrixRespawnTracker tracker([&now]() { return now; }, cfg);

  // Burn all three attempts.
  for (int i = 0; i < 3; ++i) {
    MatrixRespawnDecision d = tracker.evaluate(true, false);
    ASSERT_TRUE(d.attempt) << "attempt " << i;
    tracker.onAttemptStarted();
    now += 70000;
  }
  EXPECT_EQ(3, tracker.attemptsInWindow());
  EXPECT_FALSE(tracker.evaluate(true, false).attempt);

  // Past the 10 min window the cap clears and attempt numbering restarts.
  now += cfg.windowMs;
  MatrixRespawnDecision d = tracker.evaluate(true, false);
  ASSERT_TRUE(d.attempt);
  EXPECT_EQ(1, d.attemptNumber);
  EXPECT_EQ(1, tracker.attemptsInWindow());
}

TEST(MatrixRespawnPolicy, CustomConfigCapsAttemptsAndWindow) {
  MatrixRespawnConfig cfg;
  cfg.maxAttempts = 1;
  cfg.windowMs = 30000;
  MatrixRespawnDecision d = decideMatrixRespawn(true, false, 1, 600000, cfg);
  EXPECT_FALSE(d.attempt);
  EXPECT_EQ(std::string("attempt-cap"), std::string(d.reason));

  d = decideMatrixRespawn(true, false, 0, 0, cfg);
  ASSERT_TRUE(d.attempt);
  EXPECT_EQ(1, d.attemptNumber);
}

}  // namespace
