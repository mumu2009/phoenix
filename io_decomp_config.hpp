/* io_decomp_config.hpp - io.decomp.* flag/knob resolution (defaults OFF).

   The v10.1 high-dim decomposition path is flag-gated: with
   io.decomp.enabled=false (the default) every consumer uses the legacy path
   byte-identically.  No config file key is added here; resolveConfig falls
   back to the in-code defaults and accepts the env override first.

   Keys / env (all resolved through phoenix::resolveConfig):
     io.decomp.enabled        false   AI_IO_DECOMP_ENABLED
     io.decomp.unitQueryDim   128     AI_IO_DECOMP_UNIT_QUERY_DIM
     io.decomp.maxHitsPerFrame 32     AI_IO_DECOMP_MAX_HITS_PER_FRAME
     io.decomp.minWeight      0.05    AI_IO_DECOMP_MIN_WEIGHT
     io.decomp.graphRadius    2       AI_IO_DECOMP_GRAPH_RADIUS
     io.decomp.aliasTable     ""      AI_IO_DECOMP_ALIAS_TABLE
       (empty = identity; a path here is reserved for the KVM alias table used
        by fuseMemeSets; A4/A5 do not need it yet.)
*/
#pragma once

#include <string>

#include "phoenix_config.hpp"

namespace phoenix {
namespace io {
namespace decomp {

struct Config {
  bool enabled{false};
  int unitQueryDim{128};
  int maxHitsPerFrame{32};
  double minWeight{0.05};
  int graphRadius{2};
  std::string aliasTable; /* empty = identity */
};

/* Pure defaults (unit-testable without touching config/env). */
inline Config defaults() { return Config{}; }

/* Resolve config/env -> defaults. Call sites cache this per operation; the
   values are cheap snapshots and the flag is not hot-reloaded mid-call. */
inline Config load() {
  Config c;
  c.enabled = phoenix::resolveConfig<bool>("io.decomp.enabled", false,
                                           "AI_IO_DECOMP_ENABLED");
  c.unitQueryDim = phoenix::resolveConfig<int>(
      "io.decomp.unitQueryDim", 128, "AI_IO_DECOMP_UNIT_QUERY_DIM");
  c.maxHitsPerFrame = phoenix::resolveConfig<int>(
      "io.decomp.maxHitsPerFrame", 32, "AI_IO_DECOMP_MAX_HITS_PER_FRAME");
  c.minWeight = phoenix::resolveConfig<double>(
      "io.decomp.minWeight", 0.05, "AI_IO_DECOMP_MIN_WEIGHT");
  c.graphRadius = phoenix::resolveConfig<int>(
      "io.decomp.graphRadius", 2, "AI_IO_DECOMP_GRAPH_RADIUS");
  c.aliasTable = phoenix::resolveConfig<std::string>(
      "io.decomp.aliasTable", std::string(), "AI_IO_DECOMP_ALIAS_TABLE");
  return c;
}

}  // namespace decomp
}  // namespace io
}  // namespace phoenix
