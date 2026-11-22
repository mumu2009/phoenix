/* audio_env_unit_wiring.hpp - product seam: env decomposer -> SemanticUnit.

   One implementation used by BOTH the product (MixedModalConceptBridge::encode
   in external_mixed_modal_io.cpp) and the isolated verification harness
   (tools/audio_env_decomp_probe.cpp), so the verified path is the wired path.

   Contract (doc/v10.1/audio_signal_matrix.md §A):
     * [F,4096] per-40 ms signal rows -> SemanticUnit::unitQuerySequence
       (only when nothing else produced rows: the io.matrix.* path wins);
     * `meme_env_*` hits -> SemanticUnit::memeSet, fused through
       fuseMemeSets() (union, partition of unity, same-source max) when the unit
       already carries hits from another extractor;
     * word gating: a word survives only where OUR env stream says speech
       (per word when ASR timestamps are present, utterance-level otherwise);
       kept words replace metadata["transcript"]/["asrWords"], suppressed ones
       are counted and (for the utterance case) kept in metadata for audit.

   Everything is additive metadata; on any decode/model failure the unit is left
   untouched and `envDecompError` is recorded (fail-open).
*/
#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "audio_env_decomposer.hpp"
#include "semantic_unit.hpp"

namespace phoenix {
namespace io {
namespace decomp {
namespace audioenv {

/* Apply the environment-sound decomposer to one audio unit.
   `configOverride` / `injected` exist for tests (pass nullptr in product code:
   the cached io.decomp.audioEnv.* snapshot and the process-wide decomposer are
   used).  Returns true when at least the rows or the meme set were attached. */
inline bool applyAudioEnvToUnit(phoenix::multimodal::SemanticUnit &unit,
                                const std::vector<std::uint8_t> &payload,
                                const std::string &mimeType,
                                const std::string &asrWordsJson,
                                const AudioEnvConfig *configOverride = nullptr,
                                const AudioEnvDecomposer *injected = nullptr) {
  const AudioEnvConfig &cfg = configOverride ? *configOverride : audioEnvConfig();
  /* Flag off => the legacy unit is returned untouched and not a single
     metadata key is added (byte-identical legacy path, io.decomp.default off). */
  if (!cfg.enabled) return false;
  const AudioEnvUnitResult env =
      decomposeAudioUnit(payload, mimeType, cfg, asrWordsJson, injected);
  if (!env.ok) {
    unit.metadata["envDecompError"] = env.error;
    return false;
  }
  bool attached = false;
  const bool rowsAttached = unit.unitQuerySequence.empty();
  if (rowsAttached) {
    unit.unitQuerySequence = env.rows;
    attached = !env.rows.empty();
  }
  unit.metadata["envDecomp"] = kExtractorId;
  unit.metadata["envHopMs"] = std::to_string(cfg.hopMs);
  unit.metadata["envFrameCount"] = std::to_string(env.frames);
  unit.metadata["envRowDim"] = std::to_string(env.rowDim);
  unit.metadata["envRowsAttached"] = rowsAttached ? "true" : "false";
  unit.metadata["envStats"] = env.statsJson;
  if (!env.memeSet.empty()) {
    if (unit.memeSet.empty()) {
      unit.memeSet = env.memeSet;
    } else {
      unit.memeSet =
          phoenix::memetic::fuseMemeSets({unit.memeSet, env.memeSet});
    }
    attached = true;
    unit.metadata["envMemeHits"] = std::to_string(unit.memeSet.hits.size());
    if (!unit.memeSet.hits.empty())
      unit.metadata["envMemeTop"] = unit.memeSet.hits.front().memeId;
  }
  if (cfg.gateWords) {
    unit.metadata["envWordGateMode"] = env.gate.mode;
    unit.metadata["envWordGateRate"] = std::to_string(env.gate.gatingRate);
    if (!env.words.empty()) {
      unit.metadata["envWordsIn"] = std::to_string(env.gate.wordsIn);
      unit.metadata["envWordsKept"] = std::to_string(env.gate.kept.size());
      unit.metadata["envWordsSuppressed"] =
          std::to_string(env.gate.wordsSuppressed);
      unit.metadata["asrWords"] = wordsToJson(env.gate.kept);
      std::string keptText;
      for (const auto &w : env.gate.kept) {
        if (!keptText.empty()) keptText.push_back(' ');
        keptText += w.text;
      }
      unit.metadata["transcript"] = keptText;
    } else {
      /* no timestamps: utterance-level test on the transcript */
      auto trIt = unit.metadata.find("transcript");
      if (trIt != unit.metadata.end() && !trIt->second.empty() &&
          env.gate.mode == "utterance" &&
          env.gate.utteranceSpeechShare < cfg.gateMinSpeech) {
        unit.metadata["envWordsSuppressedText"] = trIt->second;
        trIt->second.clear();
      }
    }
  }
  return attached;
}

}  // namespace audioenv
}  // namespace decomp
}  // namespace io
}  // namespace phoenix
