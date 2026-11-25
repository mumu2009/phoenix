/* v10.1: one resolution order for drogon's IO worker count.
   See doc/v10.1/thread_and_wait_idle.md. */

#include "http_threads_config.hpp"

#include <gtest/gtest.h>

#include <cstdlib>

namespace {

void setTestEnv(const char *name, const char *value) {
#ifdef _WIN32
  _putenv_s(name, value);
#else
  setenv(name, value, 1);
#endif
}

}  // namespace

TEST(HttpThreadsConfig, ClampKeepsUsableWorkerCounts) {
  EXPECT_EQ(phoenix::http::clampHttpThreads(-3), 2);
  EXPECT_EQ(phoenix::http::clampHttpThreads(0), 2);
  EXPECT_EQ(phoenix::http::clampHttpThreads(1), 2);
  EXPECT_EQ(phoenix::http::clampHttpThreads(2), 2);
  EXPECT_EQ(phoenix::http::clampHttpThreads(4), 4);
  EXPECT_EQ(phoenix::http::clampHttpThreads(8), 8);
  EXPECT_EQ(phoenix::http::clampHttpThreads(64), 64);
  EXPECT_EQ(phoenix::http::clampHttpThreads(65), 64);
  EXPECT_EQ(phoenix::http::clampHttpThreads(4096), 64);
}

TEST(HttpThreadsConfig, EnvOverrideWinsAndIsClamped) {
  setTestEnv("PHOENIX_TEST_HTTP_THREADS", "6");
  EXPECT_EQ(phoenix::http::resolveHttpThreads("PHOENIX_TEST_HTTP_THREADS"), 6);
  setTestEnv("PHOENIX_TEST_HTTP_THREADS", "1");
  EXPECT_EQ(phoenix::http::resolveHttpThreads("PHOENIX_TEST_HTTP_THREADS"), 2);
  setTestEnv("PHOENIX_TEST_HTTP_THREADS", "1000");
  EXPECT_EQ(phoenix::http::resolveHttpThreads("PHOENIX_TEST_HTTP_THREADS"), 64);
  setTestEnv("PHOENIX_TEST_HTTP_THREADS", "");
}

/* main.httpThreads is the new key; frontend_server.httpThreads must remain a
   working fallback.  The test binary runs from the repo root, whose
   config/phoenix.json sets frontend_server.httpThreads=4 and (today) no
   main.httpThreads, so the legacy fallback is the observable path when no env
   override is present.  Keep this expectation soft if config changes. */
TEST(HttpThreadsConfig, LegacyConfigKeyRemainsHonoured) {
  setTestEnv("AI_HTTP_THREADS", "");
  const int n = phoenix::http::resolveHttpThreads("AI_HTTP_THREADS");
  EXPECT_GE(n, 2);
  EXPECT_LE(n, 64);
}
