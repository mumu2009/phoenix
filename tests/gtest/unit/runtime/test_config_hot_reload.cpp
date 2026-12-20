/* Unit tests for the v10.2 config/feature hot-reload MVP.
   Covers: atomic snapshot swap, validation + last-good fallback, mtime/SIGHUP
   request-driven reload, the io.decomp::live() generation cache, C21 host-hook
   reconfiguration, and concurrent readers during repeated reloads. */

#include <gtest/gtest.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <string>
#include <thread>
#include <vector>

#include "io_decomp_config.hpp"
#include "meme_lineage_host_hook.hpp"
#include "phoenix_config.hpp"

namespace {

namespace fs = std::filesystem;

void clearFlagEnv() {
#ifdef _WIN32
  _putenv_s("AI_IO_MATRIX_DIRECT", "");
  _putenv_s("AI_IO_DECOMP_GRAPH_WINDOW", "");
  _putenv_s("AI_LINEAGE_HOST_HOOK_ENABLED", "");
#else
  unsetenv("AI_IO_MATRIX_DIRECT");
  unsetenv("AI_IO_DECOMP_GRAPH_WINDOW");
  unsetenv("AI_LINEAGE_HOST_HOOK_ENABLED");
#endif
}

nlohmann::json makeConfig(bool matrixDirect, bool graphWindow, bool hostHook) {
  nlohmann::json j;
  j["main"]["configHotReload"] = true;
  j["io"]["matrix"]["direct"] = matrixDirect;
  j["io"]["decomp"]["graphWindow"] = graphWindow;
  j["io"]["lineageHostHook"]["enabled"] = hostHook;
  return j;
}

class ConfigHotReloadMvpTest : public ::testing::Test {
 protected:
  fs::path dir;
  fs::path path;

  void writeConfig(const nlohmann::json& j) {
    std::ofstream f(path, std::ios::binary | std::ios::trunc);
    f << j.dump(2);
    f.close();
  }

  void SetUp() override {
    clearFlagEnv();
    const auto stamp =
        std::chrono::steady_clock::now().time_since_epoch().count();
    dir = fs::temp_directory_path() /
          ("phoenix_hot_reload_mvp_" + std::to_string(stamp));
    fs::create_directories(dir);
    path = dir / "phoenix.json";
    writeConfig(makeConfig(false, false, false));
    phoenix::PhoenixConfig::instance().load(path);
  }

  void TearDown() override {
    /* Leave an empty snapshot so later gtest cases do not inherit test flags. */
    if (fs::exists(path)) {
      writeConfig(nlohmann::json::object());
      phoenix::PhoenixConfig::instance().reloadNow();
    }
    std::error_code ec;
    fs::remove_all(dir, ec);
  }
};

}  // namespace

TEST_F(ConfigHotReloadMvpTest, AtomicSwapValidationAndLastGoodFallback) {
  using phoenix::PhoenixConfig;
  auto& pc = PhoenixConfig::instance();

  EXPECT_FALSE(phoenix::cfgOr<bool>("io.matrix.direct", false));
  EXPECT_FALSE(phoenix::io::decomp::live().graphWindow);
  EXPECT_FALSE(phoenix::memetic::lineage_host::lineageHostHook().enabled());
  const std::uint64_t genBefore = pc.generation();

  writeConfig(makeConfig(true, true, true));
  phoenix::ReloadResult r = pc.reloadNow();
  EXPECT_TRUE(r.applied);
  EXPECT_TRUE(r.contentChanged);
  EXPECT_GT(r.generation, genBefore);
  EXPECT_TRUE(std::any_of(r.changedHotKeys.begin(), r.changedHotKeys.end(),
                          [](const std::string& s) {
                            return s.find("io.matrix.direct:false->true") !=
                                   std::string::npos;
                          }));

  EXPECT_TRUE(phoenix::cfgOr<bool>("io.matrix.direct", false));
  EXPECT_TRUE(phoenix::io::decomp::live().graphWindow);
  EXPECT_TRUE(phoenix::memetic::lineage_host::lineageHostHook().enabled());

  /* A half-written file must not replace the last-good snapshot. */
  {
    std::ofstream f(path, std::ios::binary | std::ios::trunc);
    f << "{ \"io\": {";
  }
  r = pc.reloadNow();
  EXPECT_FALSE(r.applied);
  EXPECT_FALSE(r.error.empty());
  EXPECT_EQ(r.generation, pc.generation());
  EXPECT_TRUE(phoenix::cfgOr<bool>("io.matrix.direct", false));
  EXPECT_TRUE(phoenix::io::decomp::live().graphWindow);
  EXPECT_TRUE(phoenix::memetic::lineage_host::lineageHostHook().enabled());

  /* A well-formed file with a mistyped hot flag is rejected as a whole. */
  {
    auto bad = makeConfig(true, true, true);
    bad["io"]["matrix"]["direct"] = "yes";
    writeConfig(bad);
  }
  const std::uint64_t genBeforeBadType = pc.generation();
  r = pc.reloadNow();
  EXPECT_FALSE(r.applied);
  EXPECT_NE(r.error.find("io.matrix.direct"), std::string::npos);
  EXPECT_EQ(r.generation, genBeforeBadType);
  EXPECT_TRUE(phoenix::cfgOr<bool>("io.matrix.direct", false));

  /* Rollback: a valid all-false config is applied again. */
  writeConfig(makeConfig(false, false, false));
  r = pc.reloadNow();
  EXPECT_TRUE(r.applied);
  EXPECT_FALSE(phoenix::cfgOr<bool>("io.matrix.direct", false));
  EXPECT_FALSE(phoenix::io::decomp::live().graphWindow);
  EXPECT_FALSE(phoenix::memetic::lineage_host::lineageHostHook().enabled());
}

TEST_F(ConfigHotReloadMvpTest, ContentFingerprintAndSignalRequestsDriveReload) {
  using phoenix::PhoenixConfig;
  auto& pc = PhoenixConfig::instance();

  /* No change: watcher poll is a no-op. */
  phoenix::ReloadResult r = pc.reloadIfChanged();
  EXPECT_FALSE(r.applied);
  EXPECT_TRUE(r.error.empty());

  std::this_thread::sleep_for(std::chrono::milliseconds(40));
  writeConfig(makeConfig(true, false, false));
  {
    /* Explicitly advance mtime: some filesystems/toolchains round file times
       to whole seconds, and this test must not depend on wall-clock sleep. */
    std::error_code ec;
    auto t = fs::last_write_time(path, ec);
    ASSERT_FALSE(ec);
    fs::last_write_time(path, t + std::chrono::seconds(2), ec);
    ASSERT_FALSE(ec);
  }
  r = pc.reloadIfChanged();
  EXPECT_TRUE(r.applied);
  EXPECT_TRUE(phoenix::cfgOr<bool>("io.matrix.direct", false));

  /* SIGHUP path: requestReload() is the signal-safe flag; the watcher thread
     drains it in reloadIfChanged() even when no file mtime changed. */
  PhoenixConfig::requestReload();
  r = pc.reloadIfChanged();
  EXPECT_TRUE(r.applied);
  EXPECT_FALSE(r.contentChanged);
  EXPECT_TRUE(phoenix::cfgOr<bool>("io.matrix.direct", false));
}

TEST_F(ConfigHotReloadMvpTest, WatcherOptInDefaultsOff) {
  using phoenix::PhoenixConfig;
  auto& pc = PhoenixConfig::instance();

  /* SetUp writes only the legacy switch (true), no opt-in key: off. */
  EXPECT_FALSE(phoenix::configHotReloadOptedIn());

  auto withOptIn = makeConfig(false, false, false);
  withOptIn["main"]["configHotReloadOptIn"] = true;
  writeConfig(withOptIn);
  ASSERT_TRUE(pc.reloadNow().applied);
  EXPECT_TRUE(phoenix::configHotReloadOptedIn());

  /* The legacy switch can still force it off even when opted in. */
  auto legacyOff = makeConfig(false, false, false);
  legacyOff["main"]["configHotReload"] = false;
  legacyOff["main"]["configHotReloadOptIn"] = true;
  writeConfig(legacyOff);
  ASSERT_TRUE(pc.reloadNow().applied);
  EXPECT_FALSE(phoenix::configHotReloadOptedIn());

  /* Opt-in false + legacy true is off as well. */
  auto optInOff = makeConfig(false, false, false);
  optInOff["main"]["configHotReloadOptIn"] = false;
  writeConfig(optInOff);
  ASSERT_TRUE(pc.reloadNow().applied);
  EXPECT_FALSE(phoenix::configHotReloadOptedIn());
}

TEST_F(ConfigHotReloadMvpTest, HostHookRefreshesOnlyWhenSettingsChange) {
  using phoenix::PhoenixConfig;
  using phoenix::memetic::lineage_host::lineageHostHook;
  auto& pc = PhoenixConfig::instance();
  auto& hook = lineageHostHook();

  /* Establish the disabled baseline regardless of earlier test ordering. */
  writeConfig(makeConfig(false, false, false));
  ASSERT_TRUE(pc.reloadNow().applied);
  hook.refreshFromConfig();
  ASSERT_FALSE(hook.enabled());

  writeConfig(makeConfig(false, false, true));
  ASSERT_TRUE(pc.reloadNow().applied);
  EXPECT_TRUE(hook.refreshFromConfig());
  EXPECT_TRUE(hook.enabled());
  EXPECT_FALSE(hook.refreshFromConfig()); /* same settings: no reconfig */

  writeConfig(makeConfig(false, false, false));
  ASSERT_TRUE(pc.reloadNow().applied);
  EXPECT_TRUE(hook.refreshFromConfig());
  EXPECT_FALSE(hook.enabled());
}

TEST_F(ConfigHotReloadMvpTest, ConcurrentReadersDuringRepeatedReloads) {
  using phoenix::PhoenixConfig;
  auto& pc = PhoenixConfig::instance();
  auto& hook = phoenix::memetic::lineage_host::lineageHostHook();

  std::atomic<bool> stop{false};
  std::atomic<std::uint64_t> observations{0};
  std::vector<std::thread> readers;
  for (int i = 0; i < 4; ++i) {
    readers.emplace_back([&] {
      while (!stop.load(std::memory_order_acquire)) {
        const bool a = phoenix::cfgOr<bool>("io.matrix.direct", false);
        const bool b = phoenix::cfgOr<bool>("io.matrix.enabled", true);
        const bool c = phoenix::io::decomp::live().graphWindow;
        const bool d = hook.enabled();
        observations.fetch_add(1 + (a ? 1 : 0) + (b ? 1 : 0) + (c ? 1 : 0) +
                                   (d ? 1 : 0),
                               std::memory_order_relaxed);
      }
    });
  }

  for (int i = 0; i < 40; ++i) {
    const bool on = (i % 2) == 0;
    writeConfig(makeConfig(on, on, on));
    const auto r = pc.reloadNow();
    EXPECT_TRUE(r.applied);
  }
  stop.store(true, std::memory_order_release);
  for (auto& t : readers) t.join();
  EXPECT_GT(observations.load(), 0);

  writeConfig(makeConfig(false, false, false));
  ASSERT_TRUE(pc.reloadNow().applied);
  EXPECT_FALSE(phoenix::cfgOr<bool>("io.matrix.direct", false));
}
