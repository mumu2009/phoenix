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

   v10.1 audio environment-sound decomposer (ours, contract-exact per 40 ms;
   doc/v10.1/audio_env_decomp_wiring.md).  Its own flag is separate from
   io.decomp.enabled so the audio decomposer can be armed without turning on
   the meme-set unit fallback:

     io.decomp.audioEnv.enabled        false  AI_IO_DECOMP_AUDIOENV_ENABLED
     io.decomp.audioEnv.model          runtime_store/models/audio_decomp/
                                       env_cpp_20261122/env_decomposer.v1.json
                                              AI_IO_DECOMP_AUDIOENV_MODEL
     io.decomp.audioEnv.hopMs          40     AI_IO_DECOMP_AUDIOENV_HOP_MS
     io.decomp.audioEnv.rowDim         4096   AI_IO_DECOMP_AUDIOENV_ROW_DIM
     io.decomp.audioEnv.memeThreshold  0.35   AI_IO_DECOMP_AUDIOENV_MEME_THRESHOLD
     io.decomp.audioEnv.maxRows        0      AI_IO_DECOMP_AUDIOENV_MAX_ROWS
                                              (0 = all frames)
     io.decomp.audioEnv.gateWords      true   AI_IO_DECOMP_AUDIOENV_GATE_WORDS
     io.decomp.audioEnv.gateMinSpeech  0.50   AI_IO_DECOMP_AUDIOENV_GATE_MIN_SPEECH
       (words whose env p_speech falls below this are suppressed; with no word
        spans the gate degrades to an utterance-level speech-share test)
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

/* -------------------------------------------------------------------------
   Audio environment-sound decomposer knobs (v10.1).  Defaults keep the whole
   path OFF; enabling requires io.decomp.audioEnv.enabled (or its env var).
   ------------------------------------------------------------------------- */
struct AudioEnvConfig {
  bool enabled{false};
  std::string modelPath;      /* contract JSON exported by
                                 tools/audio_env_decomp_export.py */
  int hopMs{40};              /* contract grid: frame i = [i*40,(i+1)*40) ms */
  int rowDim{4096};           /* signal-matrix row width ([F,4096]) */
  double memeThreshold{0.35}; /* p(class) >= threshold -> meme_env_<class> hit */
  int maxRows{0};             /* 0 = every 40 ms frame */
  bool gateWords{true};       /* suppress ASR words on non-speech frames */
  double gateMinSpeech{0.50}; /* word kept iff mean env p_speech >= this */
};

inline AudioEnvConfig audioEnvDefaults() { return AudioEnvConfig{}; }

inline AudioEnvConfig loadAudioEnv() {
  AudioEnvConfig c;
  c.enabled = phoenix::resolveConfig<bool>(
      "io.decomp.audioEnv.enabled", false, "AI_IO_DECOMP_AUDIOENV_ENABLED");
  c.modelPath = phoenix::resolveConfig<std::string>(
      "io.decomp.audioEnv.model",
      std::string("runtime_store/models/audio_decomp/env_cpp_20261122/"
                  "env_decomposer.v1.json"),
      "AI_IO_DECOMP_AUDIOENV_MODEL");
  c.hopMs = phoenix::resolveConfig<int>("io.decomp.audioEnv.hopMs", 40,
                                        "AI_IO_DECOMP_AUDIOENV_HOP_MS");
  if (c.hopMs <= 0) c.hopMs = 40;
  c.rowDim = phoenix::resolveConfig<int>("io.decomp.audioEnv.rowDim", 4096,
                                         "AI_IO_DECOMP_AUDIOENV_ROW_DIM");
  if (c.rowDim < 8) c.rowDim = 8;
  c.memeThreshold = phoenix::resolveConfig<double>(
      "io.decomp.audioEnv.memeThreshold", 0.35,
      "AI_IO_DECOMP_AUDIOENV_MEME_THRESHOLD");
  c.maxRows = phoenix::resolveConfig<int>("io.decomp.audioEnv.maxRows", 0,
                                          "AI_IO_DECOMP_AUDIOENV_MAX_ROWS");
  if (c.maxRows < 0) c.maxRows = 0;
  c.gateWords = phoenix::resolveConfig<bool>(
      "io.decomp.audioEnv.gateWords", true,
      "AI_IO_DECOMP_AUDIOENV_GATE_WORDS");
  c.gateMinSpeech = phoenix::resolveConfig<double>(
      "io.decomp.audioEnv.gateMinSpeech", 0.50,
      "AI_IO_DECOMP_AUDIOENV_GATE_MIN_SPEECH");
  return c;
}

}  // namespace decomp
}  // namespace io
}  // namespace phoenix
