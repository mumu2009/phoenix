/* audio_env_decomp_probe.cpp - isolated verification of the C++ env-sound
   decomposer (v10.1).  Standalone harness: no gateway, no llama-server, no
   production config, no writes outside the paths it is given.

   What it proves, on the KNOWN evaluation set:
     1. front-end/classifier parity: the C++ per-40 ms predictions reproduce
        the Python prototype's held-out MUSAN frame accuracy (0.6248057635259218
        over 7079 frames) and agree frame-by-frame (same split, same frame
        sampling: min(N,40) evenly spaced frames per file);
     2. contract: [F,4096] signal rows, one per 40 ms frame, state in channels
        0..7;
     3. meme-set coverage/dominance on the four demo clips;
     4. the fused tuple is non-degenerate (mean hits/frame > 1 and > 1 distinct
        top meme across clips);
     5. IExtractor contract compliance via ExtractorRegistry;
     6. word gating rate by the env stream on the same ASR words the prototype
        produced (music/noise words suppressed).

   Build (see build\tmp\audio_env_probe_20261122\build.bat):
     g++ -std=c++20 -O2 tools/audio_env_decomp_probe.cpp \
         phoenix/audio_env_decomposer.cpp phoenix/memetic_frame.cpp
*/

#include "audio_env_decomposer.hpp"
#include "memetic_frame.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

namespace fs = std::filesystem;
using nlohmann::json;
using namespace phoenix::io::decomp::audioenv;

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

bool loadWav(const std::string &p, std::vector<float> &pcm, std::string *err) {
  std::vector<std::uint8_t> bytes;
  if (!readBytes(p, bytes)) {
    if (err) *err = "unreadable: " + p;
    return false;
  }
  std::vector<std::int16_t> s;
  if (!decodeWavPcm16(bytes, s, nullptr, err)) return false;
  pcm.resize(s.size());
  for (std::size_t i = 0; i < s.size(); ++i) pcm[i] = static_cast<float>(s[i]) / 32768.0f;
  return true;
}

/* numpy.linspace(0, n-1, take).astype(int) for n >= 1, take >= 1. */
std::vector<std::size_t> sampleIndices(std::size_t n, std::size_t take) {
  std::vector<std::size_t> idx;
  if (n == 0 || take == 0) return idx;
  take = std::min(take, n);
  idx.reserve(take);
  if (take == 1) {
    idx.push_back(0);
    return idx;
  }
  const double step = static_cast<double>(n - 1) / static_cast<double>(take - 1);
  for (std::size_t i = 0; i < take; ++i) {
    if (i + 1 == take) {
      idx.push_back(n - 1); /* numpy forces the endpoint */
      continue;
    }
    idx.push_back(static_cast<std::size_t>(0.0 + step * static_cast<double>(i)));
  }
  return idx;
}

std::string fnum(double v) {
  std::ostringstream oss;
  oss << std::setprecision(17) << v;
  return oss.str();
}

}  // namespace

int main(int argc, char **argv) {
  std::string modelPath = R"(runtime_store/models/audio_decomp/env_cpp_20261122/env_decomposer.v1.json)";
  std::string evalPath = R"(runtime_store/models/audio_decomp/env_cpp_20261122/eval_manifest.json)";
  std::string outPath;
  for (int i = 1; i < argc; ++i) {
    const std::string a = argv[i];
    if (a == "--model" && i + 1 < argc) modelPath = argv[++i];
    else if (a == "--eval" && i + 1 < argc) evalPath = argv[++i];
    else if (a == "--out" && i + 1 < argc) outPath = argv[++i];
  }

  phoenix::io::decomp::AudioEnvConfig cfg;
  cfg.enabled = true;
  cfg.modelPath = modelPath;
  cfg.rowDim = 4096;
  cfg.hopMs = 40;
  std::string err;
  auto dec = AudioEnvDecomposer::load(cfg, &err);
  if (!dec || !dec->ready()) {
    std::cerr << "[probe] FATAL: decomposer not ready: " << err << std::endl;
    return 2;
  }
  const ModelInfo &info = dec->info();
  std::cout << "[probe] model=" << modelPath << "\n"
            << "[probe] format=" << info.format << " classes=";
  for (const auto &c : info.classes) std::cout << c << ",";
  std::cout << " hopMs=" << info.hopMs << " threshold=" << info.memeThreshold
            << "\n[probe] reference frame accuracy=" << fnum(info.referenceFrameAccuracy)
            << " over " << info.referenceHeldoutFrames << " held-out frames\n";

  std::vector<std::uint8_t> evalBytes;
  if (!readBytes(evalPath, evalBytes)) {
    std::cerr << "[probe] FATAL: eval manifest unreadable: " << evalPath << std::endl;
    return 2;
  }
  const json eval = json::parse(evalBytes.begin(), evalBytes.end());
  const std::string root = eval.value("root", std::string("."));
  const std::size_t maxFramesPerFile = eval.value("maxFramesPerFile", static_cast<std::size_t>(40));
  const std::size_t truncateSamples = eval.value("truncateSamples", static_cast<std::size_t>(0));

  json out = json::object();
  out["probe"] = "tools/audio_env_decomp_probe.cpp";
  out["model"] = modelPath;
  out["evalManifest"] = evalPath;
  out["extractorId"] = dec->id();
  out["modality"] = dec->modality();
  out["modelInfo"] = {{"format", info.format},
                      {"classes", info.classes},
                      {"hopMs", info.hopMs},
                      {"sampleRate", info.sampleRate},
                      {"nFft", info.nFft},
                      {"featureDim", info.featureDim},
                      {"stateDim", info.stateDim},
                      {"memeThreshold", info.memeThreshold},
                      {"memePrefix", info.memePrefix},
                      {"weightSha256", info.weightSha256},
                      {"sourceNpz", info.sourceNpz},
                      {"referenceFrameAccuracy", info.referenceFrameAccuracy},
                      {"referenceHeldoutFrames", info.referenceHeldoutFrames}};

  /* ---------------- 1. held-out frame accuracy parity ---------------- */
  std::vector<std::int8_t> refPred;
  std::vector<float> refProbs;
  {
    std::vector<std::uint8_t> b;
    const std::string predFile = eval.value("referencePredFile", std::string());
    const std::string probsFile = eval.value("referenceProbsFile", std::string());
    if (!predFile.empty() && readBytes((fs::path(evalPath).parent_path() / predFile).string(), b)) {
      refPred.assign(reinterpret_cast<const std::int8_t *>(b.data()),
                     reinterpret_cast<const std::int8_t *>(b.data()) + b.size());
    }
    if (!probsFile.empty() && readBytes((fs::path(evalPath).parent_path() / probsFile).string(), b)) {
      refProbs.resize(b.size() / sizeof(float));
      std::memcpy(refProbs.data(), b.data(), b.size());
    }
  }

  std::size_t correct = 0, total = 0, agree = 0, compared = 0, filesRead = 0, filesFailed = 0;
  std::array<std::array<std::size_t, 3>, 3> conf{};
  double maxAbsProbDiff = 0.0;
  double decomposeMs = 0.0;   /* decomposer CPU only, file I/O excluded */
  std::size_t timedFrames = 0;
  const auto tStart = std::chrono::steady_clock::now();
  json perFile = json::array();
  for (const auto &h : eval["heldout"]) {
    const std::string rel = h.value("path", std::string());
    const std::string label = h.value("label", std::string());
    int labelIdx = -1;
    for (std::size_t c = 0; c < info.classes.size(); ++c)
      if (info.classes[c] == label) labelIdx = static_cast<int>(c);
    std::vector<float> pcm;
    std::string werr;
    if (labelIdx < 0 || !loadWav((fs::path(root) / rel).string(), pcm, &werr)) {
      ++filesFailed;
      continue;
    }
    /* the prototype caps every training/eval file at 30 s before feature
       extraction, so the eval frame set is the truncated file's frames */
    if (truncateSamples > 0 && pcm.size() > truncateSamples) pcm.resize(truncateSamples);
    ++filesRead;
    const auto tA = std::chrono::steady_clock::now();
    const auto frames = dec->analyzeSamples(pcm);
    const auto tB = std::chrono::steady_clock::now();
    decomposeMs += std::chrono::duration<double, std::milli>(tB - tA).count();
    timedFrames += frames.size();
    const auto idx = sampleIndices(frames.size(), maxFramesPerFile);
    for (std::size_t j = 0; j < idx.size(); ++j) {
      const EnvFrame &f = frames[idx[j]];
      const int pred = f.topClass;
      const std::size_t gi = total;
      ++total;
      if (pred == labelIdx) ++correct;
      if (pred >= 0 && pred < 3 && labelIdx >= 0)
        conf[static_cast<std::size_t>(labelIdx)][static_cast<std::size_t>(pred)] += 1;
      if (gi < refPred.size()) {
        ++compared;
        if (refPred[gi] == static_cast<std::int8_t>(pred)) ++agree;
        if (!refProbs.empty() && gi * 3 + 2 < refProbs.size()) {
          for (std::size_t c = 0; c < 3; ++c)
            maxAbsProbDiff = std::max(
                maxAbsProbDiff,
                std::abs(static_cast<double>(refProbs[gi * 3 + c]) -
                         static_cast<double>(f.probs[c])));
        }
      }
    }
  }
  const double accuracy = total ? static_cast<double>(correct) / static_cast<double>(total) : 0.0;
  out["heldout"] = {{"files", filesRead},
                    {"filesFailed", filesFailed},
                    {"frames", total},
                    {"correct", correct},
                    {"frameAccuracy", accuracy},
                    {"referenceFrameAccuracy", info.referenceFrameAccuracy},
                    {"absoluteDeltaVsReference",
                     std::abs(accuracy - info.referenceFrameAccuracy)},
                    {"referencePredFrames", compared},
                    {"argmaxAgreement", compared ? static_cast<double>(agree) / static_cast<double>(compared) : 0.0},
                    {"maxAbsProbDiffVsReference", maxAbsProbDiff},
                    {"chance", 1.0 / 3.0},
                    {"confusionTruePred",
                     {{conf[0][0], conf[0][1], conf[0][2]},
                      {conf[1][0], conf[1][1], conf[1][2]},
                      {conf[2][0], conf[2][1], conf[2][2]}}}};
  std::cout << "[probe] held-out: " << filesRead << " files / " << total
            << " frames  accuracy=" << fnum(accuracy) << " (reference "
            << fnum(info.referenceFrameAccuracy) << ")  agreement="
            << fnum(compared ? static_cast<double>(agree) / static_cast<double>(compared) : 0.0)
            << "  maxAbsProbDiff=" << fnum(maxAbsProbDiff) << "\n";
  std::cout << "[probe] confusion true\\pred = ["
            << conf[0][0] << "," << conf[0][1] << "," << conf[0][2] << "]["
            << conf[1][0] << "," << conf[1][1] << "," << conf[1][2] << "]["
            << conf[2][0] << "," << conf[2][1] << "," << conf[2][2] << "]\n";

  /* ---------------- 2-4. clips: rows, meme sets, fused tuple --------- */
  json clips = json::array();
  double allHits = 0.0;
  std::size_t allFrames = 0;
  std::set<std::string> allTopMemes, allMemes;
  std::size_t totalKept = 0, totalWords = 0, totalGated = 0;
  std::vector<float> firstPcm;
  for (const auto &c : eval["clips"]) {
    const std::string name = c.value("name", std::string());
    const std::string rel = c.value("path", std::string());
    const std::string expect = c.value("label", std::string());
    std::vector<float> pcm;
    std::string werr;
    if (!loadWav((fs::path(root) / rel).string(), pcm, &werr)) {
      clips.push_back({{"name", name}, {"error", werr}});
      continue;
    }
    if (firstPcm.empty()) firstPcm = pcm;
    const auto tA = std::chrono::steady_clock::now();
    const auto frames = dec->analyzeSamples(pcm);
    const auto tB = std::chrono::steady_clock::now();
    decomposeMs += std::chrono::duration<double, std::milli>(tB - tA).count();
    timedFrames += frames.size();
    const auto rows = dec->signalRows(frames, cfg.rowDim);
    json stats = json::parse(envStatsJson(frames, cfg.hopMs));

    /* [F,4096] contract check */
    bool widthOk = true;
    std::size_t rowWidth = rows.empty() ? 0 : rows.front().size();
    for (const auto &r : rows) widthOk = widthOk && r.size() == cfg.rowDim;
    std::size_t stateNonZero = 0;
    if (!rows.empty())
      for (std::size_t i = 0; i < 8 && i < rows.front().size(); ++i)
        stateNonZero += (rows.front()[i] != 0.0f) ? 1 : 0;

    /* dominance of the expected class over the clip */
    int expectIdx = -1;
    for (std::size_t i = 0; i < info.classes.size(); ++i)
      if (info.classes[i] == expect) expectIdx = static_cast<int>(i);
    std::size_t dom = 0;
    std::set<std::string> topMemes;
    for (const auto &f : frames) {
      if (expectIdx >= 0 && f.topClass == expectIdx) ++dom;
      if (!f.hits.empty()) topMemes.insert(f.hits.front().memeId);
      if (!f.hits.empty()) allTopMemes.insert(f.hits.front().memeId);
      for (const auto &hh : f.hits) allMemes.insert(hh.memeId);
    }
    allHits += static_cast<double>(stats["meanHitsPerFrame"].get<double>()) *
               static_cast<double>(frames.size());
    allFrames += frames.size();

    /* unit-level meme set (what the SemanticUnit carries) */
    const auto unitSet = dec->unitSet(frames);
    json unitHits = json::array();
    for (const auto &hh : unitSet.hits)
      unitHits.push_back({{"meme", hh.memeId}, {"weight", hh.weight},
                          {"conf", hh.confidence}, {"span", {hh.spanBegin, hh.spanEnd}}});

    /* ---------------- 5. word gating ---------------- */
    std::string perr;
    const json wordsJson = c.value("asrWords", json::array());
    const std::vector<WordSpan> words =
        parseAsrWordsJson(wordsJson.dump(), &perr);
    GateOptions gopt;
    gopt.enabled = true;
    gopt.minSpeech = 0.50;
    const GateResult gate = gateWords(words, frames, gopt);
    /* threshold sweep on the same words: does ANY p_speech threshold separate
       true words (FSC) from music hallucinations?  (answered in the report) */
    json sweep = json::array();
    for (double th : {0.2, 0.35, 0.5, 0.7}) {
      GateOptions o;
      o.enabled = true;
      o.minSpeech = th;
      const GateResult g = gateWords(words, frames, o);
      json keptWords = json::array();
      for (const auto &w : g.kept) keptWords.push_back(w.text);
      sweep.push_back({{"minSpeech", th},
                       {"mode", g.mode},
                       {"kept", g.kept.size()},
                       {"suppressed", g.wordsSuppressed},
                       {"gatingRate", g.gatingRate},
                       {"keptWords", keptWords}});
    }
    totalWords += gate.wordsIn;
    totalKept += gate.kept.size();
    totalGated += gate.wordsSuppressed;
    json kept = json::array(), suppressed = json::array();
    std::string keptText, suppText;
    for (const auto &w : gate.kept) {
      kept.push_back(w.text);
      keptText += (keptText.empty() ? "" : " ") + w.text;
    }
    for (const auto &w : gate.suppressed) {
      suppressed.push_back(w.text);
      suppText += (suppText.empty() ? "" : " ") + w.text;
    }

    /* ---------------- 5c. product seam: decomposeAudioUnit ---------------- */
    std::vector<std::uint8_t> clipBytes;
    std::string seamErr;
    json seam = json::object();
    if (readBytes((fs::path(root) / rel).string(), clipBytes)) {
      const AudioEnvUnitResult seamRes =
          decomposeAudioUnit(clipBytes, "audio/wav", cfg, wordsJson.dump(), dec.get());
      seam = {{"ok", seamRes.ok},
              {"error", seamRes.error},
              {"frames", seamRes.frames},
              {"rowDim", seamRes.rowDim},
              {"rows", seamRes.rows.size()},
              {"memeHits", seamRes.memeSet.hits.size()},
              {"topMeme",
               seamRes.memeSet.hits.empty() ? std::string()
                                            : seamRes.memeSet.hits.front().memeId},
              {"gateMode", seamRes.gate.mode},
              {"gatingRate", seamRes.gate.gatingRate},
              {"statsHasCoverage",
               !seamRes.statsJson.empty() &&
                   seamRes.statsJson.find("hitCoverage") != std::string::npos},
              {"matchesDirectFrames", seamRes.frames == frames.size()},
              {"matchesDirectRows", seamRes.rows.size() == rows.size()},
              {"matchesDirectGate", seamRes.gate.wordsSuppressed == gate.wordsSuppressed}};
      if (!seamRes.ok) seamErr = seamRes.error;
    }
    seam["errorDetail"] = seamErr;

    json firstFrames = json::array();
    for (std::size_t i = 0; i < std::min<std::size_t>(3, frames.size()); ++i) {
      json st = json::array();
      for (float v : frames[i].state) st.push_back(v);
      json pr = json::array();
      for (float v : frames[i].probs) pr.push_back(v);
      firstFrames.push_back({{"t_ms", frames[i].timeMs},
                             {"state", st},
                             {"probs", pr},
                             {"topClass", info.classes[static_cast<std::size_t>(frames[i].topClass)]}});
    }

    json cj = {{"name", name},
               {"path", rel},
               {"expectedClass", expect},
               {"frames", frames.size()},
               {"durationMs", static_cast<std::int64_t>(frames.size()) * cfg.hopMs},
               {"rows", rows.size()},
               {"rowDim", rowWidth},
               {"rowDimIs4096", widthOk && rowWidth == cfg.rowDim},
               {"firstRowStateNonZero", stateNonZero},
               {"hitCoverage", stats["hitCoverage"]},
               {"meanHitsPerFrame", stats["meanHitsPerFrame"]},
               {"maxHitsPerFrame", stats["maxHitsPerFrame"]},
               {"distinctMemePatterns", stats["distinctMemePatterns"]},
               {"nonDegenerate", stats["nonDegenerate"]},
               {"topClassCounts", stats["topClassCounts"]},
               {"meanClassProbs", stats["meanClassProbs"]},
               {"expectedClassDominance",
                frames.empty() ? 0.0 : static_cast<double>(dom) / static_cast<double>(frames.size())},
               {"distinctTopMemes", topMemes},
               {"unitSetHits", unitHits},
               {"unitSetTop", unitSet.hits.empty() ? std::string() : unitSet.hits.front().memeId},
               {"firstFrames", firstFrames},
               {"gateSweep", sweep},
               {"productSeam", seam},
               {"wordGate",
                {{"mode", gate.mode},
                 {"wordsIn", gate.wordsIn},
                 {"wordsKept", gate.kept.size()},
                 {"wordsSuppressed", gate.wordsSuppressed},
                 {"gatingRate", gate.gatingRate},
                 {"utteranceSpeechShare", gate.utteranceSpeechShare},
                 {"kept", kept},
                 {"suppressed", suppressed},
                 {"keptText", keptText},
                 {"suppressedText", suppText}}}};
    clips.push_back(cj);
    std::cout << "[probe] clip " << name << ": frames=" << frames.size()
              << " rows=" << rows.size() << " dim=" << rowWidth
              << " hitCov=" << fnum(cj["hitCoverage"].get<double>())
              << " hits/frame=" << fnum(cj["meanHitsPerFrame"].get<double>())
              << " patterns=" << cj["distinctMemePatterns"]
              << " dominance(" << expect << ")=" << fnum(cj["expectedClassDominance"].get<double>())
              << " gate=" << gate.mode << " " << gate.kept.size() << "/" << gate.wordsIn
              << " rate=" << fnum(gate.gatingRate)
              << " seamOk=" << (seam["ok"].get<bool>() ? "true" : "false") << "\n";
  }

  const double meanHitsAll = allFrames ? allHits / static_cast<double>(allFrames) : 0.0;
  const double wallS =
      std::chrono::duration<double>(std::chrono::steady_clock::now() - tStart).count();
  out["performance"] = {
      {"decomposedFrames", timedFrames},
      {"decomposeCpuMs", decomposeMs},
      {"msPerFrame", timedFrames ? decomposeMs / static_cast<double>(timedFrames) : 0.0},
      {"realtimeFraction",
       timedFrames ? (decomposeMs / 1000.0) / (static_cast<double>(timedFrames) * 0.040)
                   : 0.0},
      {"wallSeconds", wallS}};
  std::cout << "[probe] performance: " << timedFrames << " frames in "
            << fnum(decomposeMs) << " ms decomposer CPU = "
            << fnum(timedFrames ? decomposeMs / static_cast<double>(timedFrames) : 0.0)
            << " ms/frame (" << fnum(timedFrames ? (decomposeMs / 1000.0) /
                                                       (static_cast<double>(timedFrames) * 0.040)
                                                 : 0.0)
            << "x of real time); probe wall " << fnum(wallS) << " s\n";
  out["clips"] = clips;
  out["fusedTuple"] = {
      {"frames", allFrames},
      {"meanHitsPerFrame", meanHitsAll},
      {"distinctTopMemesAcrossClips", allTopMemes.size()},
      {"distinctMemesAcrossClips", allMemes.size()},
      {"hitsGreaterThanOne", meanHitsAll > 1.0},
      {"distinctTopGreaterThanOne", allTopMemes.size() > 1},
      {"nonDegenerate", meanHitsAll > 1.0 && allTopMemes.size() > 1}};
  out["wordGate"] = {{"wordsIn", totalWords},
                     {"wordsKept", totalKept},
                     {"wordsSuppressed", totalGated},
                     {"gatingRate", totalWords ? static_cast<double>(totalGated) /
                                                    static_cast<double>(totalWords)
                                              : 0.0}};
  std::cout << "[probe] fused tuple: meanHits/frame=" << fnum(meanHitsAll)
            << " distinctTopMemes=" << allTopMemes.size()
            << " distinctMemes=" << allMemes.size()
            << " nonDegenerate=" << ((meanHitsAll > 1.0 && allTopMemes.size() > 1) ? "true" : "false")
            << "\n[probe] word gate: " << totalGated << "/" << totalWords
            << " suppressed (rate " << fnum(totalWords ? static_cast<double>(totalGated) /
                                                            static_cast<double>(totalWords)
                                                      : 0.0) << ")\n";

  /* ---------------- 5b. IExtractor / ExtractorRegistry contract ------- */
  {
    phoenix::memetic::ExtractorRegistry reg;
    bool registered = reg.registerExtractor(dec);
    auto found = reg.find(dec->id());
    const auto ids = reg.list();
    std::span<const float> span(firstPcm.data(), firstPcm.size());
    auto set = found ? found->extract(span, firstPcm.size()) : phoenix::memetic::FrameMemeSet{};
    json hits = json::array();
    for (const auto &h : set.hits)
      hits.push_back({{"meme", h.memeId}, {"w", h.weight}, {"conf", h.confidence},
                      {"modality", h.modality}, {"extractor", h.extractorId},
                      {"span", {h.spanBegin, h.spanEnd}}});
    out["extractorContract"] = {
        {"registered", registered},
        {"registeredId", dec->id()},
        {"foundViaRegistry", static_cast<bool>(found)},
        {"registryIds", ids},
        {"extractHits", hits},
        {"extractHitCount", set.hits.size()},
        {"partitionOfUnity", set.partitionOfUnity()},
        {"pouWithinOne", set.partitionOfUnity() <= 1.0 + 1e-9}};
    std::cout << "[probe] IExtractor: registered=" << (registered ? "true" : "false")
              << " found=" << (found ? "true" : "false")
              << " extractHits=" << set.hits.size()
              << " PoU=" << fnum(set.partitionOfUnity()) << "\n";
  }

  if (!outPath.empty()) {
    std::ofstream f(outPath);
    f << out.dump(1);
    std::cout << "[probe] wrote " << outPath << std::endl;
  } else {
    std::cout << out.dump(1) << std::endl;
  }
  return 0;
}
