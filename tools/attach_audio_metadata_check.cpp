/* attach_audio_metadata_check.cpp - type-check the exact statements added to
   main_hub_parts/116_section_tail.inc (attachAudio: carry phoenix.asr.v1 word
   spans into packet metadata) without compiling the whole gateway TU.

   Why: `g++ -fsyntax-only main.cpp` cannot run in this sidecar because
   jwt-cpp's `#include <picojson.h>` dependency is absent from the local conan
   cache (a pre-existing environment gap, hit at
   000_section_before_config.inc:5, i.e. before the 116 section is reached).
   This TU reproduces the same nlohmann::json expressions so a type error there
   is still caught.

   Build: build\tmp\audio_env_v2_20261122\build_all.bat
*/

#include <iostream>
#include <string>

#include <nlohmann/json.hpp>

int main() {
  /* request body shape (`payload` is nlohmann::json in the gateway) */
  nlohmann::json payload = {
      {"action", "attachAudio"},
      {"content", "UklGRg=="},
      {"mimeType", "audio/wav"},
      {"sampleRate", 16000},
      {"asrWords",
       {{"schema", "phoenix.asr.v1"},
        {"model", "vosk"},
        {"words",
         {{{"text", "turn"}, {"start_ms", 120}, {"end_ms", 340}, {"conf", 0.97}}}}}},
  };
  /* a string payload must also work (the /speech/analyze handoff shape) */
  nlohmann::json payloadAsString = {
      {"asrWords",
       R"({"schema":"phoenix.asr.v1","words":[{"text":"turn","start_ms":120,"end_ms":340}]})"},
  };

  int checks = 0;
  for (const auto *p : {&payload, &payloadAsString}) {
    nlohmann::json pkt_metadata = nlohmann::json::object();
    pkt_metadata["sampleRate"] = p->value("sampleRate", 16000);
    /* --- the statements added in 116_section_tail.inc --- */
    if (p->contains("asrWords")) {
      const auto &asrWords = (*p)["asrWords"];
      pkt_metadata["asrWords"] = asrWords.is_string()
                                     ? asrWords.get<std::string>()
                                     : asrWords.dump();
    }
    if (p->contains("transcript") && (*p)["transcript"].is_string())
      pkt_metadata["transcript"] = (*p)["transcript"].get<std::string>();
    /* ---------------------------------------------------- */
    if (!pkt_metadata.contains("asrWords") ||
        pkt_metadata["asrWords"].get<std::string>().empty()) {
      std::cerr << "[attach-meta] FAIL: asrWords not forwarded" << std::endl;
      return 1;
    }
    if (pkt_metadata["asrWords"].get<std::string>().find("phoenix.asr.v1") ==
        std::string::npos) {
      std::cerr << "[attach-meta] FAIL: schema missing from forwarded payload"
                << std::endl;
      return 1;
    }
    ++checks;
  }
  std::cout << "[attach-meta] ok: " << checks
            << "/2 request shapes forward asrWords (object + JSON string)"
            << std::endl;
  return 0;
}
