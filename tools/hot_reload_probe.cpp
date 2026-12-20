/* tools/hot_reload_probe.cpp - process-level proof harness for the v10.2
   config/feature hot-reload MVP.

   It runs the SAME watcher helper as the gateway (phoenix::startConfigReloadWatcher)
   and reads the same runtime flag resolvers used by the production consumers:
     * io.matrix.direct via resolveConfig(..., "AI_IO_MATRIX_DIRECT")
     * io.decomp.graphWindow via phoenix::io::decomp::live()
     * io.lineageHostHook.enabled via LineageHostHook (config-generation refresh)
   The probe PID stays fixed for its whole life.  tools/hot_reload_mvp_proof.py
   rewrites only the config file and verifies the in-process flags flip without
   a restart. */

#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <string>
#include <thread>

#ifdef _WIN32
#include <process.h>
#define PHX_GETPID() _getpid()
#else
#include <unistd.h>
#define PHX_GETPID() getpid()
#endif

#include "io_decomp_config.hpp"
#include "meme_lineage_host_hook.hpp"
#include "phoenix_config.hpp"

namespace {

std::atomic<int> gReloadSeq{0};
std::atomic<int> gStateSeq{0};

bool envPresent(const char* name) {
  const char* v = std::getenv(name);
  return v && *v;
}

void printState(const std::string& tag) {
  const bool matrixDirect = phoenix::resolveConfig<bool>(
      "io.matrix.direct", false, "AI_IO_MATRIX_DIRECT");
  const phoenix::io::decomp::Config& decomp = phoenix::io::decomp::live();
  const bool hookEnabled =
      phoenix::memetic::lineage_host::lineageHostHook().enabled();
  const int seq = gStateSeq.fetch_add(1) + 1;
  std::cout << "PROBE_STATE {\"seq\":" << seq << ",\"tag\":\"" << tag
            << "\",\"pid\":" << static_cast<long long>(PHX_GETPID())
            << ",\"generation\":"
            << phoenix::PhoenixConfig::instance().generation()
            << ",\"matrixDirect\":" << (matrixDirect ? "true" : "false")
            << ",\"graphWindow\":" << (decomp.graphWindow ? "true" : "false")
            << ",\"hostHookEnabled\":" << (hookEnabled ? "true" : "false")
            << ",\"matrixDirectEnv\":"
            << (envPresent("AI_IO_MATRIX_DIRECT") ? "true" : "false")
            << ",\"graphWindowEnv\":"
            << (envPresent("AI_IO_DECOMP_GRAPH_WINDOW") ? "true" : "false")
            << ",\"hostHookEnv\":"
            << (envPresent("AI_LINEAGE_HOST_HOOK_ENABLED") ? "true" : "false")
            << "}" << std::endl;
}

}  // namespace

int main(int argc, char** argv) {
  std::string configPath;
  int intervalMs = 1000;
  for (int i = 1; i < argc; ++i) {
    const std::string a = argv[i];
    if (a == "--config" && i + 1 < argc) {
      configPath = argv[++i];
    } else if (a == "--interval-ms" && i + 1 < argc) {
      intervalMs = std::atoi(argv[++i]);
    } else {
      std::cerr << "usage: hot_reload_probe --config <phoenix.json> "
                   "[--interval-ms N]" << std::endl;
      return 2;
    }
  }
  if (configPath.empty()) {
    std::cerr << "missing --config" << std::endl;
    return 2;
  }
  if (intervalMs < 50) intervalMs = 50;

  try {
    phoenix::PhoenixConfig::instance().load(configPath);
  } catch (const std::exception& e) {
    std::cerr << "load failed: " << e.what() << std::endl;
    return 3;
  }

  phoenix::PhoenixConfig::instance().setReloadHook([] {
    /* Mirrors the gateway: refresh C21's cached settings, then emit the
       effective runtime flags after the snapshot swap. */
    phoenix::memetic::lineage_host::lineageHostHook().refreshFromConfig();
    printState("reload_hook");
    gReloadSeq.fetch_add(1);
  });

  std::atomic<bool> stop{false};
  phoenix::startConfigReloadWatcher(
      [&stop] { return stop.load(std::memory_order_acquire); }, intervalMs);

  printState("initial");

  /* Stay alive until the driver closes stdin or sends "quit". */
  std::string line;
  while (std::getline(std::cin, line)) {
    if (line == "quit") break;
  }
  stop.store(true, std::memory_order_release);
  std::this_thread::sleep_for(std::chrono::milliseconds(intervalMs + 100));
  std::cout << "PROBE_EXIT {\"reloads\":" << gReloadSeq.load() << "}"
            << std::endl;
  return 0;
}
