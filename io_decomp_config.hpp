/* io_decomp_config.hpp - io.decomp.* flag/knob resolution (defaults OFF).

   The v10.1 high-dim decomposition path is flag-gated: with
   io.decomp.enabled=false (the default) every consumer uses the legacy path
   byte-identically.  No config file key is added here; resolveConfig falls
   back to the in-code defaults and accepts the env override first.

   Keys / env (all resolved through phoenix::resolveConfig):
     io.decomp.enabled        false   AI_IO_DECOMP_ENABLED
     io.decomp.graphWindow    false   AI_IO_DECOMP_GRAPH_WINDOW
       (A5 MemeGraph::buildWindow(FrameMemeSet) product caller; independent of
        io.decomp.enabled so the native-width A4 row fallback stays parked)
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

#include <cstdint>
#include <string>
#include <vector>

#include "phoenix_config.hpp"

namespace phoenix {
namespace io {
namespace decomp {

struct Config {
  bool enabled{false};
  /* A5 only: MemeGraph::buildWindow(FrameMemeSet) outline seeding.  Kept
     separate from `enabled` so A5 can be evaluated without arming A4 rows. */
  bool graphWindow{false};
  int unitQueryDim{128};
  int maxHitsPerFrame{32};
  double minWeight{0.05};
  int graphRadius{2};
  std::string aliasTable; /* empty = identity */
};

/* Pure defaults (unit-testable without touching config/env). */
inline Config defaults() { return Config{}; }

/* Resolve config/env -> defaults.  Call sites that need product flags to be
   hot-reloadable use live(): a thread-local snapshot re-resolved whenever
   PhoenixConfig's generation changes.  load() remains the explicit
   one-shot snapshot for startup banners and tests. */
inline Config load() {
  Config c;
  c.enabled = phoenix::resolveConfig<bool>("io.decomp.enabled", false,
                                           "AI_IO_DECOMP_ENABLED");
  c.graphWindow = phoenix::resolveConfig<bool>(
      "io.decomp.graphWindow", false, "AI_IO_DECOMP_GRAPH_WINDOW");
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

/* Hot-reloadable view: one atomic generation check per call, re-resolve only
   after a config swap.  The returned reference points at thread-local storage
   and stays valid on the calling thread; a reload on another thread is picked
   up on the next call. */
inline const Config& live() {
  thread_local std::uint64_t cachedGeneration = static_cast<std::uint64_t>(-1);
  thread_local Config cached;
  const std::uint64_t gen = phoenix::PhoenixConfig::instance().generation();
  if (gen != cachedGeneration) {
    cached = load();
    cachedGeneration = gen;
  }
  return cached;
}

/* -------------------------------------------------------------------------
   v10.1 memetic delivery guard (pure; no I/O, no default change).

   The memetic data layer produces 128-d hash rows (memeSetToUnitQuery at
   io.decomp.unitQueryDim) while the serving model consumes n_embd-wide rows
   (main.inference.llamaEmbDim; matrix artifacts are 4096-d).  The split
   dispatch drops any width != n_embd unless io.decomp.send128 is on AND the
   128->n_embd projector is loaded.  With the defaults (send128=false) an
   armed memetic producer therefore produces rows that never reach the model.

   The SignalMemeProducer additionally emits only when row width ==
   prototypeDim; a 4096-d matrix/audioEnv unit yields 0 signal hits.

   guardMemeDelivery() makes both facts explicit for the startup log so an
   armed-but-inert configuration is visible instead of silent.  It is
   deliberately side-effect free and does not change any dispatch decision. */
enum class MemeRowFate { Off, Keep, Project, Drop };

inline const char *memeRowFateName(MemeRowFate f) {
  switch (f) {
    case MemeRowFate::Off:
      return "off";
    case MemeRowFate::Keep:
      return "keep";
    case MemeRowFate::Project:
      return "project";
    case MemeRowFate::Drop:
      return "drop";
  }
  return "?";
}

struct MemeDeliveryGuard {
  bool producerEnabled{false};
  bool signalProducerEnabled{false};
  bool decompEnabled{false};
  int unitQueryDim{0};
  int nEmbd{0};
  bool send128{false};
  int prototypeDim{0};
  MemeRowFate textRowFate{MemeRowFate::Off};
  /* true when the signal prototype width equals the 4096-d matrix width. */
  bool signalPrototypeMatchesMatrix{true};
  std::vector<std::string> warnings;

  bool hasWarnings() const { return !warnings.empty(); }

  std::string summary() const {
    std::string s;
    s += "producer=";
    s += producerEnabled ? "on" : "off";
    s += " decomp=";
    s += decompEnabled ? "on" : "off";
    s += " unitQueryDim=" + std::to_string(unitQueryDim);
    s += " n_embd=" + std::to_string(nEmbd);
    s += " send128=";
    s += send128 ? "on" : "off";
    s += " textRows=";
    s += memeRowFateName(textRowFate);
    s += " signalProducer=";
    s += signalProducerEnabled ? "on" : "off";
    s += " prototypeDim=" + std::to_string(prototypeDim);
    s += " signalRowsMatchMatrix=";
    s += signalPrototypeMatchesMatrix ? "yes" : "no";
    return s;
  }
};

/* producerEnabled: io.memeProducer.enabled (text and/or signal).
   signalProducerEnabled: the signal producer is the one that has the
   prototype-width constraint (prototypeDim vs matrix row width).
   window width passed as nEmbd; `unitQueryDim` is what A4 emits. */
inline MemeDeliveryGuard guardMemeDelivery(bool producerEnabled,
                                           bool signalProducerEnabled,
                                           bool decompEnabled, int unitQueryDim,
                                           int nEmbd, bool send128,
                                           int prototypeDim) {
  MemeDeliveryGuard g;
  g.producerEnabled = producerEnabled;
  g.signalProducerEnabled = signalProducerEnabled;
  g.decompEnabled = decompEnabled;
  g.unitQueryDim = unitQueryDim;
  g.nEmbd = nEmbd;
  g.send128 = send128;
  g.prototypeDim = prototypeDim;
  if (!producerEnabled) return g;

  /* The signal tier's width constraint is independent of io.decomp.enabled:
     the producer can run via the media attach path too.  Report it first. */
  if (signalProducerEnabled && prototypeDim > 0 && nEmbd > 0 &&
      prototypeDim != nEmbd) {
    g.signalPrototypeMatchesMatrix = false;
    g.warnings.push_back(
        "signal-meme producer prototypeDim=" + std::to_string(prototypeDim) +
        " != matrix/embedding width n_embd=" + std::to_string(nEmbd) +
        ": matrix artifacts of that width yield 0 signal hits (row width must "
        "equal prototypeDim); only the text tier contributes");
  }

  if (!decompEnabled) {
    g.textRowFate = MemeRowFate::Off;
    g.warnings.push_back(
        "io.memeProducer.enabled=true but io.decomp.enabled=false: text "
        "FrameMemeSet rows are not injected into unit packets");
    return g;
  }

  if (unitQueryDim <= 0 || nEmbd <= 0) {
    g.textRowFate = MemeRowFate::Drop;
    g.warnings.push_back(
        "invalid width: unitQueryDim or n_embd is <= 0; meme rows are dropped");
    return g;
  }

  if (unitQueryDim == nEmbd) {
    g.textRowFate = MemeRowFate::Keep;
  } else if (send128) {
    g.textRowFate = MemeRowFate::Project;
  } else {
    g.textRowFate = MemeRowFate::Drop;
    g.warnings.push_back(
        "io.decomp.enabled + meme producer are armed but " +
        std::to_string(unitQueryDim) + "-d memeSet rows (unitQueryDim) != n_embd " +
        std::to_string(nEmbd) +
        ": rows are DROPPED by the split dispatch; set "
        "io.decomp.unitQueryDim=" +
        std::to_string(nEmbd) +
        " for native-width hash rows (or io.decomp.send128=1 with a valid "
        "projector, which is a concept-space bridge, not a meme-row one)");
  }

  return g;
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
