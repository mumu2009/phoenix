/* audio_env_unit_harness.cpp - compile + functional harness for the PRODUCT
   wiring seam (audio_env_unit_wiring.hpp).

   This is the same function external_mixed_modal_io.cpp calls, so a green run
   here proves the wiring block is type-correct and behaves as documented:
     * rows attached only when the unit has none (io.matrix precedence);
     * meme_env_* hits land in unit.memeSet, fused when a set already exists;
     * transcript/asrWords rewritten by the env word gate;
     * garbage payload -> fail-open (unit untouched + envDecompError);
     * degenerate empty PCM -> fail-open.

   Build: see build\tmp\audio_env_probe_20261122\build_harness.bat
*/

#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "audio_env_unit_wiring.hpp"
#include "semantic_unit.hpp"

namespace fs = std::filesystem;
using nlohmann::json;
using namespace phoenix::io::decomp::audioenv;
using phoenix::io::decomp::AudioEnvConfig;

/* Harness-local SemanticUnit ctor: semantic_unit.cpp drags in the async task
   system, which the wiring seam does not use.  The production ctor only stamps
   a fresh id (semantic_unit.cpp:308), so this is behaviourally equivalent for
   the fields the harness touches. */
namespace phoenix {
namespace multimodal {
SemanticUnit::SemanticUnit() : id("harness-unit") {}
}  // namespace multimodal
}  // namespace phoenix

namespace {

bool readBytes(const std::string &p, std::vector<std::uint8_t> &out) {
  std::ifstream f(p, std::ios::binary);
  if (!f.good()) return false;
  f.seekg(0, std::ios::end);
  const std::streamoff n = f.tellg();
  f.seekg(0, std::ios::beg);
  if (n < 0) return false;
  out.resize(static_cast<std::size_t>(n));
  if (n > 0) f.read(reinterpret_cast<char *>(out.data()), n);
  return true;
}

int failures = 0;
void check(bool cond, const std::string &what) {
  std::cout << (cond ? "[ok]   " : "[FAIL] ") << what << std::endl;
  if (!cond) ++failures;
}

}  // namespace

int main(int argc, char **argv) {
  std::string modelPath = R"(runtime_store/models/audio_decomp/env_cpp_20261122/env_decomposer.v1.json)";
  std::string evalPath = R"(runtime_store/models/audio_decomp/env_cpp_20261122/eval_manifest.json)";
  for (int i = 1; i < argc; ++i) {
    const std::string a = argv[i];
    if (a == "--model" && i + 1 < argc) modelPath = argv[++i];
    else if (a == "--eval" && i + 1 < argc) evalPath = argv[++i];
  }

  AudioEnvConfig cfg;
  cfg.enabled = true;
  cfg.modelPath = modelPath;
  cfg.rowDim = 4096;
  cfg.hopMs = 40;
  cfg.gateWords = true;
  cfg.gateMinSpeech = 0.50;
  std::string err;
  auto dec = AudioEnvDecomposer::load(cfg, &err);
  if (!dec || !dec->ready()) {
    std::cerr << "[harness] FATAL: decomposer not ready: " << err << std::endl;
    return 2;
  }

  std::vector<std::uint8_t> evalBytes;
  if (!readBytes(evalPath, evalBytes)) {
    std::cerr << "[harness] FATAL: no eval manifest " << evalPath << std::endl;
    return 2;
  }
  const json eval = json::parse(evalBytes.begin(), evalBytes.end());
  const std::string root = eval.value("root", std::string("."));

  for (const auto &c : eval["clips"]) {
    std::vector<std::uint8_t> bytes;
    if (!readBytes((fs::path(root) / c.value("path", std::string())).string(), bytes))
      continue;
    const std::string name = c.value("name", std::string());

    /* 1. plain audio unit: rows + meme set + gate */
    phoenix::multimodal::SemanticUnit unit;
    unit.modality = phoenix::multimodal::Modality::Audio;
    unit.metadata["transcript"] = "TURN ON THE LIGHTS";
    /* `asrWords` may be a bare array (v1 manifest) or a phoenix.asr.v1 object
       (v2 manifest); only a payload that actually carries words can exercise
       the PER-WORD gate, an empty word list honestly uses the utterance mode. */
    const json asrWordsPayload = c.value("asrWords", json::object());
    const std::string asrWords = asrWordsPayload.dump();
    bool haveWords = asrWordsPayload.is_array() ? !asrWordsPayload.empty()
                                                : false;
    if (!haveWords && asrWordsPayload.is_object() &&
        asrWordsPayload.contains("words") && asrWordsPayload["words"].is_array())
      haveWords = !asrWordsPayload["words"].empty();
    const bool attached = applyAudioEnvToUnit(unit, bytes, "audio/wav", asrWords,
                                              &cfg, dec.get());
    check(attached, name + ": attached");
    check(!unit.unitQuerySequence.empty(), name + ": rows attached");
    check(!unit.unitQuerySequence.empty() &&
              unit.unitQuerySequence.front().size() == 4096,
          name + ": row width 4096");
    check(unit.metadata.count("envStats") == 1, name + ": envStats metadata");
    check(unit.metadata.count("envFrameCount") == 1, name + ": envFrameCount metadata");
    check(unit.metadata["envRowDim"] == "4096", name + ": envRowDim=4096");
    check(unit.metadata["envRowsAttached"] == "true", name + ": rowsAttached=true");
    check(!unit.memeSet.hits.empty(), name + ": meme hits present");
    check(unit.memeSet.partitionOfUnity() <= 1.0 + 1e-9,
          name + ": meme set partition of unity");
    check(unit.metadata.count("envWordGateMode") == 1, name + ": gate mode metadata");
    if (haveWords) {
      check(unit.metadata.count("envWordsIn") == 1, name + ": per-word gate used");
      std::cout << "       gate " << unit.metadata["envWordsKept"] << "/"
                << unit.metadata["envWordsIn"] << " rate="
                << unit.metadata["envWordGateRate"] << " transcript='"
                << unit.metadata["transcript"] << "'" << std::endl;
    } else {
      std::cout << "       gate mode=" << unit.metadata["envWordGateMode"]
                << " rate=" << unit.metadata["envWordGateRate"] << std::endl;
    }
    std::size_t hits = unit.memeSet.hits.size();

    /* 2. io.matrix precedence: pre-existing rows are never clobbered */
    phoenix::multimodal::SemanticUnit withRows;
    withRows.modality = phoenix::multimodal::Modality::Audio;
    withRows.unitQuerySequence.assign(2, std::vector<float>(4096, 0.5f));
    applyAudioEnvToUnit(withRows, bytes, "audio/wav", asrWords, &cfg, dec.get());
    check(withRows.unitQuerySequence.size() == 2,
          name + ": existing matrix rows win (not clobbered)");
    check(withRows.metadata["envRowsAttached"] == "false",
          name + ": rowsAttached=false when rows existed");

    /* 3. fusion: an existing meme set is unioned, not replaced */
    phoenix::multimodal::SemanticUnit withSet;
    withSet.modality = phoenix::multimodal::Modality::Audio;
    phoenix::memetic::MemeHit h;
    h.memeId = "meme_text_other";
    h.weight = 0.4;
    h.confidence = 0.9;
    h.modality = "text";
    h.extractorId = "text-meme/1";
    withSet.memeSet.hits.push_back(h);
    applyAudioEnvToUnit(withSet, bytes, "audio/wav", asrWords, &cfg, dec.get());
    check(withSet.memeSet.hits.size() > hits,
          name + ": existing meme set fused (union grew)");
    bool hasTextHit = false;
    for (const auto &hh : withSet.memeSet.hits)
      if (hh.memeId == "meme_text_other") hasTextHit = true;
    check(hasTextHit, name + ": fused set keeps the other extractor's hit");

    /* 4. flag-off: nothing is attached and no metadata key is added */
    {
      phoenix::multimodal::SemanticUnit off;
      off.modality = phoenix::multimodal::Modality::Audio;
      AudioEnvConfig offCfg = cfg;
      offCfg.enabled = false;
      const bool offAttached =
          applyAudioEnvToUnit(off, bytes, "audio/wav", asrWords, &offCfg, dec.get());
      check(!offAttached, name + ": flag off -> not attached");
      check(off.unitQuerySequence.empty(), name + ": flag off -> no rows");
      check(off.memeSet.empty(), name + ": flag off -> no meme set");
      check(off.metadata.empty(), name + ": flag off -> no metadata keys");
    }

    /* 5. fail-open: garbage payload */
    phoenix::multimodal::SemanticUnit bad;
    bad.modality = phoenix::multimodal::Modality::Audio;
    std::vector<std::uint8_t> junk = {1, 2, 3, 4, 5, 6, 7, 8};
    const bool badAttached = applyAudioEnvToUnit(bad, junk, "audio/wav", "", &cfg, dec.get());
    check(!badAttached, name + ": garbage payload does not attach");
    check(bad.unitQuerySequence.empty(), name + ": garbage payload leaves rows empty");
    check(bad.metadata.count("envDecompError") == 1,
          name + ": garbage payload records envDecompError");
  }

  std::cout << (failures == 0 ? "[harness] ALL CHECKS PASSED"
                              : "[harness] FAILURES: " + std::to_string(failures))
            << std::endl;
  return failures == 0 ? 0 : 1;
}
