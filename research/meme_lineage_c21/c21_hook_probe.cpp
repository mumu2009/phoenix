/* C21 host-hook probe: exercises the real LineageHostHook against real C18
   artifacts and the real C17 side table.  It is a test driver, not a host
   startup path.  No input file is modified. */

#include <cstddef>
#include <cstdlib>
#include <iostream>
#include <string>

#include <nlohmann/json.hpp>

#include "meme_lineage_host_hook.hpp"

using phoenix::memetic::lineage_host::HostHookSettings;
using phoenix::memetic::lineage_host::LineageHostHook;
using phoenix::memetic::lineage_host::loadHostHookSettings;

int main(int argc, char** argv) {
  HostHookSettings s;
  std::string artifact;
  std::size_t line = 0;
  bool lazy = false;
  bool show_config = false;
  for (int i = 1; i < argc; ++i) {
    const std::string a = argv[i];
    auto next = [&]() -> std::string {
      if (i + 1 >= argc) {
        std::cerr << "missing value for " << a << "\n";
        std::exit(2);
      }
      return argv[++i];
    };
    if (a == "--enabled") s.enabled = next() != "0";
    else if (a == "--observed") s.observedInApplication = next() != "0";
    else if (a == "--allow-runtime-store")
      s.allowRuntimeStoreWrites = next() != "0";
    else if (a == "--side-table") s.sideTablePath = next();
    else if (a == "--output-dir") s.outputDir = next();
    else if (a == "--artifact") artifact = next();
    else if (a == "--line") line = static_cast<std::size_t>(std::stoull(next()));
    else if (a == "--lazy") lazy = true;
    else if (a == "--show-config") show_config = true;
    else {
      std::cerr << "unknown argument: " << a << "\n";
      return 2;
    }
  }
  if (show_config) {
    const HostHookSettings c = loadHostHookSettings();
    nlohmann::json out;
    out["enabled"] = c.enabled;
    out["sideTablePath"] = c.sideTablePath;
    out["outputDir"] = c.outputDir;
    out["observedInApplication"] = c.observedInApplication;
    out["allowRuntimeStoreWrites"] = c.allowRuntimeStoreWrites;
    std::cout << out.dump() << "\n";
    return 0;
  }
  LineageHostHook hook;
  if (!lazy) hook.configure(s);
  std::string detail;
  const bool emitted = hook.observeNewArtifact(artifact, line, &detail);
  nlohmann::json result;
  result["emitted"] = emitted;
  result["detail"] = detail;
  result["emissions"] = hook.evidenceEmissions();
  result["side_table_entries"] = hook.sideTableEntries();
  result["status"] = nlohmann::json::parse(hook.status());
  std::cout << result.dump() << "\n";
  return 0;
}
