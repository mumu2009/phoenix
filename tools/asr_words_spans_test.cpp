/* asr_words_spans_test.cpp - isolated contract test for the ASR -> word-gate
   seam (v10.1 defect 1: "ASR->words SPANS ARE LOST").

   What it proves (each `check` prints ok/FAIL; exit code = number of failures):
     1. a Vosk final result whose words carry timing emits phoenix.asr.v1 words
        WITH start_ms/end_ms (+ startMs/endMs aliases) - spans are kept, not
        discarded as SpeakIO::recognizeSpeech() did before the fix;
     2. the emitted object round-trips through the GATE's own parser
        (audio_env_decomposer.cpp::parseAsrWordsJson) with identical spans, and
        gateWords() then runs in "spans" mode (per-word), not "utterance";
     3. over a batch of timed Vosk results, spans coverage is 100% >= 95%
        (acceptance (a));
     4. a word with NO engine timing is emitted with NO span keys, timed=false,
        and the gate honestly degrades to "utterance" (no fabricated span);
     5. malformed / empty / partial ASR payloads fail OPEN (no words, no spans,
        no invented text);
     6. the HAVE_VOSK-off shape (asrWordsUnavailable) is contract-versioned,
        ok=false, zero words, zero spans - so a build without Vosk can never
        fabricate a span;
     7. aliases and the v1 object are never rescaled by 1000x (the old
        "presence of a `word` key => seconds" heuristic bug).

   Build (sidecar, unique output, never compile.bat):
     see build\tmp\audio_env_v2_20261122\build_all.bat
       g++ -std=c++20 -O2 -I<repo> -I<nlohmann> asr_words_spans_test.cpp \
           audio_env_decomposer.cpp memetic_frame.cpp <jsoncpp sources>
   The test therefore links the REAL gate parser, not a copy of it.
*/

#include "asr_words_spans.hpp"
#include "audio_env_decomposer.hpp"

#include <cstdint>
#include <exception>
#include <iostream>
#include <string>
#include <vector>

using phoenix::speech::AsrWordSpan;
using phoenix::speech::AsrWordsParseResult;
using phoenix::io::decomp::audioenv::EnvFrame;
using phoenix::io::decomp::audioenv::GateOptions;
using phoenix::io::decomp::audioenv::GateResult;
using phoenix::io::decomp::audioenv::WordSpan;

namespace {

int failures = 0;

void check(bool cond, const std::string &what) {
  std::cout << (cond ? "[ok]   " : "[FAIL] ") << what << std::endl;
  if (!cond) ++failures;
}

void checkEq(long long got, long long want, const std::string &what) {
  check(got == want, what + " (got " + std::to_string(got) + ", want " +
                          std::to_string(want) + ")");
}

/* Vosk's documented final_result shape: word start/end in SECONDS. */
const char *kVoskTimed =
    R"({"result":[{"conf":0.97,"start":0.12,"end":0.34,"word":"turn"},)"
    R"({"conf":0.95,"start":0.36,"end":0.52,"word":"on"},)"
    R"({"conf":0.93,"start":0.54,"end":0.62,"word":"the"},)"
    R"({"conf":0.91,"start":0.64,"end":0.96,"word":"lights"}],)"
    R"("text":"turn on the lights"})";

/* Same engine, but the build/config supplied no per-word timing. */
const char *kVoskUntimed =
    R"({"result":[{"conf":0.97,"word":"turn"},{"conf":0.95,"word":"on"}],)"
    R"("text":"turn on"})";

/* Vosk partial result (no words at all). */
const char *kVoskPartial = R"({"partial":"turn on"})";

const char *kVoskEmpty = R"({"result":[],"text":""})";

const char *kVoskMalformed = R"({"result":[{"word":"turn",)";

/* A word list that only has the shorthand aliases (task shape). */
const char *kAliasOnly =
    R"([{"word":"ON","startMs":340,"endMs":560,"conf":0.9}])";

/* Build synthetic 40 ms frames that all look like speech (state[0] = p_speech,
   which is what the gate thresholds). */
std::vector<EnvFrame> speechFrames(std::size_t n, float p = 0.9f) {
  std::vector<EnvFrame> frames;
  frames.resize(n);
  for (std::size_t i = 0; i < n; ++i) {
    frames[i].frameIndex = i;
    frames[i].timeMs = static_cast<std::int64_t>(i) * 40;
    frames[i].state[0] = p;
    frames[i].probs[0] = p;
  }
  return frames;
}

}  // namespace

int main() {
  std::cout << "[asr-words-test] phoenix.asr.v1 span contract, defect 1"
            << std::endl;

  /* ---------------- 1. timed Vosk result keeps spans ---------------- */
  {
    const AsrWordsParseResult p = phoenix::speech::parseVoskResultWords(kVoskTimed);
    check(p.ok, "timed vosk result parses");
    checkEq(static_cast<long long>(p.words.size()), 4, "timed: 4 words");
    checkEq(static_cast<long long>(p.timedWords), 4, "timed: 4 words with spans");
    check(p.text == "turn on the lights", "timed: text preserved");
    if (p.words.size() == 4) {
      checkEq(p.words[0].startMs, 120, "timed: TURN start 0.12s -> 120ms");
      checkEq(p.words[0].endMs, 340, "timed: TURN end 0.34s -> 340ms");
      checkEq(p.words[3].startMs, 640, "timed: LIGHTS start -> 640ms");
      checkEq(p.words[3].endMs, 960, "timed: LIGHTS end -> 960ms");
      check(p.words[0].conf > 0.96 && p.words[0].conf < 0.98,
            "timed: conf carried through");
    }

    const Json::Value v1 = phoenix::speech::asrWordsV1(
        p.words, "vosk", "Vosk result[] start/end (s -> ms)", p.text);
    check(v1["schema"].asString() == "phoenix.asr.v1", "v1: schema");
    checkEq(static_cast<long long>(v1["wordCount"].asInt64()), 4,
            "v1: wordCount");
    checkEq(static_cast<long long>(v1["spansPresent"].asInt64()), 4,
            "v1: spansPresent");
    check(v1["spansCoverage"].asDouble() == 1.0, "v1: spansCoverage 1.0");
    check(v1["spansFabricated"].asBool() == false, "v1: spansFabricated=false");
    const Json::Value &w0 = v1["words"][0u];
    check(w0["text"].asString() == "turn", "v1: words[0].text");
    check(w0["word"].asString() == "turn", "v1: words[0].word alias");
    checkEq(w0["start_ms"].asInt64(), 120, "v1: words[0].start_ms");
    checkEq(w0["end_ms"].asInt64(), 340, "v1: words[0].end_ms");
    checkEq(w0["startMs"].asInt64(), 120, "v1: words[0].startMs alias (ms)");
    checkEq(w0["endMs"].asInt64(), 340, "v1: words[0].endMs alias (ms)");
    check(w0["timed"].asBool(), "v1: words[0].timed");

    /* ---------------- 2. round-trip through the GATE parser ------------ */
    const std::string dumped = phoenix::speech::dumpAsrWordsJson(v1);
    std::string err;
    const std::vector<WordSpan> gateWords =
        phoenix::io::decomp::audioenv::parseAsrWordsJson(dumped, &err);
    check(err.empty(), "gate: v1 object parses without error");
    checkEq(static_cast<long long>(gateWords.size()), 4,
            "gate: 4 words after round-trip");
    if (gateWords.size() == 4) {
      bool spansExact = true;
      for (std::size_t i = 0; i < 4; ++i) {
        spansExact = spansExact &&
                     gateWords[i].startMs == p.words[i].startMs &&
                     gateWords[i].endMs == p.words[i].endMs;
      }
      check(spansExact, "gate: spans identical after round-trip (no 1000x)");
      check(gateWords[0].text == "turn", "gate: word text preserved");
    }

    /* The gate really runs PER WORD with these spans. */
    GateOptions opt;
    opt.enabled = true;
    opt.minSpeech = 0.50;
    const GateResult g = phoenix::io::decomp::audioenv::gateWords(
        gateWords, speechFrames(40, 0.9f), opt);
    check(g.mode == "spans", "gate: mode=spans (per-word timestamps usable)");
    checkEq(static_cast<long long>(g.kept.size()), 4,
            "gate: all 4 words kept on speech frames");

    /* and a music-like frame region (low p_speech) suppresses them instead. */
    const GateResult gMusic = phoenix::io::decomp::audioenv::gateWords(
        gateWords, speechFrames(40, 0.05f), opt);
    check(gMusic.mode == "spans", "gate: music clip still uses spans mode");
    checkEq(static_cast<long long>(gMusic.kept.size()), 0,
            "gate: 0 words kept on non-speech frames");
  }

  /* ---------------- 3. batch coverage >= 95% -------------------------- */
  {
    /* 20 engine results, each word timed (the acceptance condition). */
    std::size_t wordsIn = 0, wordsWithSpan = 0, timedIn = 0;
    for (int clip = 0; clip < 20; ++clip) {
      std::string json = R"({"result":[)";
      std::string text;
      const int n = 3 + (clip % 3);
      for (int i = 0; i < n; ++i) {
        const double s = 0.10 * i + 0.05 * clip;
        const double e = s + 0.18;
        if (i) json += ",";
        json += R"({"conf":0.9,"start":)" + std::to_string(s) + R"(,"end":)" +
                std::to_string(e) + R"(,"word":"w)" + std::to_string(i) + R"("})";
        text += (text.empty() ? "" : " ") + std::string("w") + std::to_string(i);
      }
      json += R"(],"text":")" + text + R"("})";
      const AsrWordsParseResult p = phoenix::speech::parseVoskResultWords(json);
      const Json::Value v1 = phoenix::speech::asrWordsV1(
          p.words, "vosk", "test", p.text);
      const std::vector<WordSpan> gate = phoenix::io::decomp::audioenv::
          parseAsrWordsJson(phoenix::speech::dumpAsrWordsJson(v1), nullptr);
      wordsIn += p.words.size();
      timedIn += p.timedWords;
      for (const auto &w : gate) {
        if (w.endMs > w.startMs) ++wordsWithSpan;
      }
    }
    const double cov = wordsIn ? static_cast<double>(wordsWithSpan) /
                                     static_cast<double>(wordsIn)
                               : 0.0;
    std::cout << "       batch: " << wordsIn << " words, " << timedIn
              << " timed by the engine, " << wordsWithSpan
              << " spans survive to the gate (coverage " << cov << ")"
              << std::endl;
    check(cov >= 0.95, "batch: span coverage >= 95% when words carry timing");
  }

  /* ---------------- 4. untimed words: no fabricated span ------------- */
  {
    const AsrWordsParseResult p = phoenix::speech::parseVoskResultWords(kVoskUntimed);
    check(p.ok, "untimed: parses");
    checkEq(static_cast<long long>(p.words.size()), 2, "untimed: 2 words");
    checkEq(static_cast<long long>(p.timedWords), 0, "untimed: 0 spans");
    const Json::Value v1 =
        phoenix::speech::asrWordsV1(p.words, "vosk", "test", p.text);
    checkEq(static_cast<long long>(v1["spansPresent"].asInt64()), 0,
            "untimed: spansPresent=0");
    check(v1["spansCoverage"].asDouble() == 0.0, "untimed: coverage 0");
    const Json::Value &w0 = v1["words"][0u];
    check(!w0.isMember("start_ms") && !w0.isMember("startMs") &&
              !w0.isMember("start"),
          "untimed: NO start key emitted (nothing fabricated)");
    check(!w0.isMember("end_ms") && !w0.isMember("endMs") && !w0.isMember("end"),
          "untimed: NO end key emitted");
    check(w0["timed"].asBool() == false, "untimed: timed=false");

    std::string err;
    const std::vector<WordSpan> gate = phoenix::io::decomp::audioenv::
        parseAsrWordsJson(phoenix::speech::dumpAsrWordsJson(v1), &err);
    checkEq(static_cast<long long>(gate.size()), 2,
            "untimed: gate parser still sees 2 words");
    bool anySpan = false;
    for (const auto &w : gate)
      if (w.endMs > w.startMs) anySpan = true;
    check(!anySpan, "untimed: gate sees no usable span");
    GateOptions opt;
    opt.enabled = true;
    opt.minSpeech = 0.50;
    const GateResult g =
        phoenix::io::decomp::audioenv::gateWords(gate, speechFrames(40), opt);
    check(g.mode == "utterance",
          "untimed: gate degrades to utterance mode (documented fallback)");
    checkEq(static_cast<long long>(g.kept.size()), 2,
            "untimed: utterance-level keeps the words on a speech clip");
  }

  /* ---------------- 5. malformed / empty / partial: fail open -------- */
  {
    const char *bad[] = {kVoskMalformed, kVoskEmpty, kVoskPartial};
    const char *names[] = {"malformed", "empty", "partial"};
    for (int i = 0; i < 3; ++i) {
      const AsrWordsParseResult p = phoenix::speech::parseVoskResultWords(bad[i]);
      const Json::Value v1 =
          phoenix::speech::asrWordsV1(p.words, "vosk", "test", p.text);
      checkEq(static_cast<long long>(v1["wordCount"].asInt64()), 0,
              std::string(names[i]) + ": 0 words");
      checkEq(static_cast<long long>(v1["spansPresent"].asInt64()), 0,
              std::string(names[i]) + ": 0 spans");
      if (i == 0) check(!p.ok, "malformed: reported as unusable (ok=false)");
      if (i > 0) check(p.ok, std::string(names[i]) + ": valid empty payload");
    }
  }

  /* ---------------- 6. HAVE_VOSK off: no spans at all ---------------- */
  {
    const Json::Value off =
        phoenix::speech::asrWordsUnavailable("vosk not enabled");
    check(off["schema"].asString() == "phoenix.asr.v1",
          "vosk-off: schema still versioned");
    check(off["ok"].asBool() == false, "vosk-off: ok=false");
    check(off["available"].asBool() == false, "vosk-off: available=false");
    check(off["error"].asString() == "vosk not enabled",
          "vosk-off: reason recorded");
    checkEq(static_cast<long long>(off["wordCount"].asInt64()), 0,
            "vosk-off: 0 words");
    checkEq(static_cast<long long>(off["spansPresent"].asInt64()), 0,
            "vosk-off: 0 spans");
    check(off["spansCoverage"].asDouble() == 0.0, "vosk-off: coverage 0");
    check(!off.isMember("text"), "vosk-off: no transcript invented");
    check(off["spansFabricated"].asBool() == false,
          "vosk-off: spansFabricated=false");
    std::string err;
    const std::vector<WordSpan> gate = phoenix::io::decomp::audioenv::
        parseAsrWordsJson(phoenix::speech::dumpAsrWordsJson(off), &err);
    check(gate.empty(), "vosk-off: gate sees zero words (cannot gate anything)");
  }

  /* ---------------- 7. alias unit handling --------------------------- */
  {
    const AsrWordsParseResult p =
        phoenix::speech::parseVoskResultWords(kAliasOnly);
    check(p.ok, "alias: parses");
    checkEq(static_cast<long long>(p.words.size()), 1, "alias: 1 word");
    checkEq(p.words.empty() ? -1 : p.words[0].startMs, 340,
            "alias: startMs is MILLISECONDS (not rescaled)");
    checkEq(p.words.empty() ? -1 : p.words[0].endMs, 560,
            "alias: endMs is MILLISECONDS (not rescaled)");

    /* Vosk native bare start/end MUST still be seconds. */
    const AsrWordsParseResult v =
        phoenix::speech::parseVoskResultWords(kVoskTimed);
    checkEq(v.words.empty() ? -1 : v.words[0].startMs, 120,
            "vosk: bare start is seconds (0.12 -> 120ms)");
  }

  std::cout << (failures == 0 ? "[asr-words-test] ALL CHECKS PASSED"
                              : "[asr-words-test] FAILURES: " +
                                    std::to_string(failures))
            << std::endl;
  return failures == 0 ? 0 : 1;
}
