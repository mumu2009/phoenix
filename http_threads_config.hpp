/* http_threads_config.hpp - one resolution order for drogon's IO worker count.

   v10.1 throughput fix (system/status incident): the gateway ran four drogon
   workers and four blocked handlers could starve every other route, including
   /api/health.  The count is now resolved from config with an explicit,
   deterministic default instead of a hardware-derived guess.

   Resolution order (first hit wins):
     1. env var passed by the caller (AI_HTTP_THREADS for the gateway,
        FRONTEND_HTTP_THREADS for the UI frontend; unchanged names)
     2. config  main.httpThreads             <- new key, v10.1
     3. config  frontend_server.httpThreads  <- legacy key, still honoured so
                                                an old config keeps working
     4. 4                                    <- explicit default (was
                                                max(4,min(16,hw)) in the
                                                gateway and max(2,min(8,hw))
                                                in the frontend)

   Why the hardware default was removed: on the 56-core reference box it
   silently produced 8-16 gateway threads for a config that never chose one,
   which both masked the saturation and made "4 vs 8" unreproducible.  Every
   shipped config (config/phoenix.json, config/phoenix.example.json) sets 4
   explicitly, so production behaviour is unchanged.
*/
#pragma once

#include "phoenix_config.hpp"

namespace phoenix {
namespace http {

/* drogon needs at least one; below two a single slow handler can starve the
   health/status routes.  64 is a sanity cap, not a recommendation. */
inline int clampHttpThreads(int raw) {
  if (raw < 2)
    return 2;
  if (raw > 64)
    return 64;
  return raw;
}

inline int legacyHttpThreads() {
  try {
    return phoenix::cfgOr<int>("frontend_server.httpThreads", 4);
  } catch (...) {
    return 4;
  }
}

/* `envName` is the pre-existing environment override for this server.  The
   main.httpThreads config value wins over the legacy config key, and the env
   var wins over both (same precedence as the rest of phoenix_config.hpp). */
inline int resolveHttpThreads(const char *envName) {
  return clampHttpThreads(
      phoenix::resolveConfig<int>("main.httpThreads", legacyHttpThreads(), envName));
}

}  // namespace http
}  // namespace phoenix
