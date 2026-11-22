/* audio_env_decomp_probe.cpp - isolated verification of the C++ env-sound
   decomposer (v10.1), now for EITHER the 3-class prototype model or the
   4-class command model (speech / command_speech / music / noise).

   Standalone harness: no gateway, no llama-server, no production config, no
   writes outside the paths it is given.

   What it proves, on the KNOWN evaluation sets:
     1. front-end/classifier parity: the C++ per-40 ms predictions reproduce the
        exporter's held-out predictions for BOTH the MUSAN split and the FSC
        command split (frame accuracy delta < 1e-3, checked and printed);
     2. contract: [F,4096] signal rows, one per 40 ms frame, state in channels
        0..7 (state[0] = p_speech = p(speech)+p(command_speech));
     3. per-class recall + confusion matrix on both held-out sets;
     4. meme-set coverage/dominance and fused-tuple non-degeneracy on the clips;
     5. IExtractor contract compliance via ExtractorRegistry;
     6. GATING SEPARABILITY (defect 2 acceptance): per-word score = overlap-
        weighted mean state[0] over the word span (the gate's exact rule) on
        real ASR words; FSC true words vs MUSAN-music hallucinations, mean
        difference + normal-approx 95% CI, threshold sweep, gate rates, and the
        "keeps >=75% of true words / suppresses >=75% of music words" test.
        The per-word scores are also compared against the reference table the
        exporter wrote (max |delta| printed).

   Build (sidecar, unique output): build\tmp\audio_env_v2_20261122\build_all.bat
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

constexpr double kZ95 = 1.959963984540054;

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

/* numpy.linspace(0, n-1, take).astype(int) */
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
      idx.push_back(n - 1);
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

/* The gate's exact rule (audio_env_decomposer.cpp::gateWords) applied to one
   word span: overlap-weighted mean of state[0] over [start,end) at 40 ms. */
double wordSpanScore(const std::vector<EnvFrame> &frames,
                     std::int64_t startMs, std::int64_t endMs) {
  const std::size_t n = frames.size();
  if (n == 0) return 0.0;
  const std::int64_t durationMs = static_cast<std::int64_t>(n) * kHopMs;
  std::int64_t a = startMs, b = endMs;
  if (b <= a) b = a + kHopMs;
  if (a < 0) a = 0;
  if (a >= durationMs) a = durationMs - kHopMs;
  if (b > durationMs) b = durationMs;
  const std::size_t i0 = static_cast<std::size_t>(a / kHopMs);
  const std::size_t i1 = std::min<std::size_t>(
      n, static_cast<std::size_t>((b + kHopMs - 1) / kHopMs));
  double sum = 0.0;
  std::size_t cnt = 0;
  for (std::size_t i = i0; i < i1 && i < n; ++i) {
    sum += static_cast<double>(frames[i].state[0]);
    ++cnt;
  }
  if (cnt) return sum / static_cast<double>(cnt);
  return static_cast<double>(frames[std::min(i0, n - 1)].state[0]);
}

struct WordScore {
  std::string clip;
  std::string group;
  std::string word;
  std::int64_t startMs{0};
  std::int64_t endMs{0};
  double score{0.0};
};

struct GroupStats {
  double mean{0.0};
  double variance{0.0}; /* sample variance (ddof = 1) */
  double min{0.0};
  double max{0.0};
  std::size_t n{0};
  std::vector<double> values;
};

GroupStats groupStats(const std::vector<double> &v) {
  GroupStats g;
  g.values = v;
  g.n = v.size();
  if (v.empty()) return g;
  double s = 0.0;
  for (double x : v) s += x;
  g.mean = s / static_cast<double>(v.size());
  double var = 0.0;
  for (double x : v) var += (x - g.mean) * (x - g.mean);
  g.variance = v.size() > 1 ? var / static_cast<double>(v.size() - 1) : 0.0;
  g.min = *std::min_element(v.begin(), v.end());
  g.max = *std::max_element(v.begin(), v.end());
  return g;
}

}  // namespace

int main(int argc, char **argv) {
  std::string modelPath =
      R"(runtime_store/models/audio_decomp/env_cmd4_20261122/env_decomposer.v2.json)";
  std::string evalPath =
      R"(runtime_store/models/audio_decomp/env_cmd4_20261122/eval_manifest.json)";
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
  const std::size_t nc = info.classes.size();
  const std::size_t stateDim = 8;
  std::cout << "[probe] model=" << modelPath << "\n"
            << "[probe] format=" << info.format << " classes(" << nc << ")=";
  for (const auto &c : info.classes) std::cout << c << ",";
  std::cout << " hopMs=" << info.hopMs << " threshold=" << info.memeThreshold
            << "\n[probe] speechGateIndex=" << dec->speechGateIndex()
            << " (state[0] = p(speech)+p(command_speech))\n";

  std::vector<std::uint8_t> evalBytes;
  if (!readBytes(evalPath, evalBytes)) {
    std::cerr << "[probe] FATAL: eval manifest unreadable: " << evalPath << std::endl;
    return 2;
  }
  const json eval = json::parse(evalBytes.begin(), evalBytes.end());
  const std::string root = eval.value("root", std::string("."));
  const std::size_t maxFramesPerFile =
      eval.value("maxFramesPerFile", static_cast<std::size_t>(40));
  const std::size_t truncateSamples =
      eval.value("truncateSamples", static_cast<std::size_t>(0));
  const fs::path evalDir = fs::path(evalPath).parent_path();

  json out = json::object();
  out["probe"] = "tools/audio_env_decomp_probe.cpp";
  out["model"] = modelPath;
  out["evalManifest"] = evalPath;
  out["extractorId"] = dec->id();
  out["modality"] = dec->modality();
  out["modelInfo"] = {{"format", info.format},
                      {"classes", info.classes},
                      {"classCount", nc},
                      {"speechGateIndex", dec->speechGateIndex()},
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

  /* ---------------- 1-3. held-out parity + recall per set -------------- */
  json heldoutSets = json::object();
  bool allParityOk = true;
  auto evalHeldoutSet = [&](const std::string &setName,
                            const json &set) -> json {
    std::vector<std::int8_t> refPred;
    std::vector<float> refProbs;
    {
      std::vector<std::uint8_t> b;
      const std::string predFile = set.value("referencePredFile", std::string());
      const std::string probsFile = set.value("referenceProbsFile", std::string());
      if (!predFile.empty() && readBytes((evalDir / predFile).string(), b)) {
        refPred.assign(reinterpret_cast<const std::int8_t *>(b.data()),
                       reinterpret_cast<const std::int8_t *>(b.data()) + b.size());
      }
      if (!probsFile.empty() && readBytes((evalDir / probsFile).string(), b)) {
        refProbs.resize(b.size() / sizeof(float));
        std::memcpy(refProbs.data(), b.data(), b.size());
      }
    }
    std::size_t correct = 0, total = 0, agree = 0, compared = 0, filesRead = 0,
                filesFailed = 0;
    std::vector<std::vector<std::size_t>> conf(
        nc, std::vector<std::size_t>(nc, 0));
    std::vector<std::size_t> perClassTotal(nc, 0);
    /* 3-class-equivalent view: speech+command_speech fold into "speech" so the
       number is comparable with the 3-class prototype's 0.6248057635259218. */
    constexpr double kProto3ClassAcc = 0.6248057635259218;
    std::vector<int> fold(nc, 0);
    for (std::size_t c = 0; c < nc; ++c) {
      const std::string &n = info.classes[c];
      fold[c] = (n == "speech" || n == "command_speech")
                    ? 0
                    : (n == "music" ? 1 : (n == "noise" ? 2 : static_cast<int>(c)));
    }
    std::size_t foldedCorrect = 0, foldedTotal = 0;
    std::vector<std::vector<std::size_t>> conf3(3, std::vector<std::size_t>(3, 0));
    double maxAbsProbDiff = 0.0;
    json perFile = json::array();
    for (const auto &h : set["heldout"]) {
      const std::string rel = h.value("path", std::string());
      const std::string label = h.value("label", std::string());
      int labelIdx = -1;
      for (std::size_t c = 0; c < nc; ++c)
        if (info.classes[c] == label) labelIdx = static_cast<int>(c);
      std::vector<float> pcm;
      std::string werr;
      if (labelIdx < 0 || !loadWav((fs::path(root) / rel).string(), pcm, &werr)) {
        ++filesFailed;
        continue;
      }
      if (truncateSamples > 0 && pcm.size() > truncateSamples)
        pcm.resize(truncateSamples);
      ++filesRead;
      const auto frames = dec->analyzeSamples(pcm);
      const auto idx = sampleIndices(frames.size(), maxFramesPerFile);
      std::size_t fileOk = 0;
      for (std::size_t j = 0; j < idx.size(); ++j) {
        const EnvFrame &f = frames[idx[j]];
        const int pred = f.topClass;
        const std::size_t gi = total;
        ++total;
        ++perClassTotal[static_cast<std::size_t>(labelIdx)];
        if (pred == labelIdx) {
          ++correct;
          ++fileOk;
        }
        if (pred >= 0 && static_cast<std::size_t>(pred) < nc)
          conf[static_cast<std::size_t>(labelIdx)]
              [static_cast<std::size_t>(pred)] += 1;
        if (fold[static_cast<std::size_t>(labelIdx)] < 3 &&
            pred >= 0 && static_cast<std::size_t>(pred) < nc &&
            fold[static_cast<std::size_t>(pred)] < 3) {
          ++foldedTotal;
          const std::size_t ft =
              static_cast<std::size_t>(fold[static_cast<std::size_t>(labelIdx)]);
          const std::size_t fp =
              static_cast<std::size_t>(fold[static_cast<std::size_t>(pred)]);
          conf3[ft][fp] += 1;
          if (ft == fp) ++foldedCorrect;
        }
        if (gi < refPred.size()) {
          ++compared;
          if (refPred[gi] == static_cast<std::int8_t>(pred)) ++agree;
          if (!refProbs.empty() && gi * nc + nc - 1 < refProbs.size()) {
            for (std::size_t c = 0; c < nc; ++c)
              maxAbsProbDiff = std::max(
                  maxAbsProbDiff,
                  std::abs(static_cast<double>(refProbs[gi * nc + c]) -
                           static_cast<double>(f.probs[c])));
          }
        }
      }
      perFile.push_back({{"path", rel}, {"frames", idx.size()}, {"correct", fileOk}});
    }
    const double accuracy =
        total ? static_cast<double>(correct) / static_cast<double>(total) : 0.0;
    const double refAcc = set.value("referenceFrameAccuracy", 0.0);
    const double delta = std::abs(accuracy - refAcc);
    const bool parityOk = delta < 1e-3;
    allParityOk = allParityOk && parityOk;
    json recall = json::object();
    for (std::size_t c = 0; c < nc; ++c) {
      const std::size_t tot = perClassTotal[c];
      recall[info.classes[c]] =
          tot ? static_cast<double>(conf[c][c]) / static_cast<double>(tot) : 0.0;
    }
    json confJ = json::array();
    for (std::size_t r = 0; r < nc; ++r) {
      json row = json::array();
      for (std::size_t c = 0; c < nc; ++c) row.push_back(conf[r][c]);
      confJ.push_back(row);
    }
    std::cout << "[probe] held-out set '" << setName << "': " << filesRead
              << " files / " << total << " frames  accuracy=" << fnum(accuracy)
              << " (reference " << fnum(refAcc) << ", delta " << fnum(delta)
              << ")  argmaxAgreement="
              << fnum(compared ? static_cast<double>(agree) /
                                     static_cast<double>(compared)
                               : 0.0)
              << "  maxAbsProbDiff=" << fnum(maxAbsProbDiff) << "\n";
    std::cout << "[probe]   recall: ";
    for (std::size_t c = 0; c < nc; ++c)
      std::cout << info.classes[c] << "=" << std::fixed << std::setprecision(4)
                << recall[info.classes[c]].get<double>() << " ";
    std::cout << std::defaultfloat << "\n[probe]   confusion true\\pred = "
              << confJ.dump() << "\n";

    return json{{"files", filesRead},
                {"filesFailed", filesFailed},
                {"frames", total},
                {"correct", correct},
                {"frameAccuracy", accuracy},
                {"merged3FrameAccuracy",
                 foldedTotal ? static_cast<double>(foldedCorrect) /
                                   static_cast<double>(foldedTotal)
                             : 0.0},
                {"merged3ConfusionTruePred",
                 {{conf3[0][0], conf3[0][1], conf3[0][2]},
                  {conf3[1][0], conf3[1][1], conf3[1][2]},
                  {conf3[2][0], conf3[2][1], conf3[2][2]}}},
                {"merged3Proto3ClassAccuracy", kProto3ClassAcc},
                {"merged3DeltaVsProto3Class",
                 std::abs((foldedTotal ? static_cast<double>(foldedCorrect) /
                                             static_cast<double>(foldedTotal)
                                       : 0.0) -
                          kProto3ClassAcc)},
                {"referenceFrameAccuracy", refAcc},
                {"absoluteDeltaVsReference", delta},
                {"reproducesTo1e3", parityOk},
                {"referencePredFrames", compared},
                {"argmaxAgreement",
                 compared ? static_cast<double>(agree) / static_cast<double>(compared)
                          : 0.0},
                {"maxAbsProbDiffVsReference", maxAbsProbDiff},
                {"chance", 1.0 / static_cast<double>(nc)},
                {"perClassRecall", recall},
                {"confusionTruePred", confJ},
                {"classes", info.classes}};
  };

  if (eval.contains("sets") && eval["sets"].is_object()) {
    for (auto it = eval["sets"].begin(); it != eval["sets"].end(); ++it)
      heldoutSets[it.key()] = evalHeldoutSet(it.key(), it.value());
  } else {
    /* v1 manifest (single MUSAN set) still supported for regression runs */
    heldoutSets["musan"] = evalHeldoutSet("musan", eval);
  }
  out["heldoutSets"] = heldoutSets;
  out["allSetsReproduceTo1e3"] = allParityOk;

  /* ---------------- 4-6. clips: rows, meme sets, gate, separability ---- */
  json clips = json::array();
  double allHits = 0.0;
  std::size_t allFrames = 0;
  std::set<std::string> allTopMemes, allMemes;
  std::vector<WordScore> wordScores;
  std::vector<float> firstPcm;
  std::size_t totalKept = 0, totalWords = 0, totalGated = 0;

  for (const auto &c : eval["clips"]) {
    const std::string name = c.value("name", std::string());
    const std::string rel = c.value("path", std::string());
    const std::string group = c.value("group", std::string("clip"));
    const std::string expect = c.value("label", std::string());
    std::vector<float> pcm;
    std::string werr;
    if (!loadWav((fs::path(root) / rel).string(), pcm, &werr)) {
      clips.push_back({{"name", name}, {"group", group}, {"error", werr}});
      continue;
    }
    if (firstPcm.empty()) firstPcm = pcm;
    const auto frames = dec->analyzeSamples(pcm);
    const auto rows = dec->signalRows(frames, cfg.rowDim);
    json stats = json::parse(envStatsJson(frames, cfg.hopMs, info.classes));

    bool widthOk = true;
    const std::size_t rowWidth = rows.empty() ? 0 : rows.front().size();
    for (const auto &r : rows) widthOk = widthOk && r.size() == cfg.rowDim;
    std::size_t stateNonZero = 0;
    if (!rows.empty())
      for (std::size_t i = 0; i < stateDim && i < rows.front().size(); ++i)
        stateNonZero += (rows.front()[i] != 0.0f) ? 1 : 0;

    int expectIdx = -1;
    for (std::size_t i = 0; i < nc; ++i)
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

    const auto unitSet = dec->unitSet(frames);
    json unitHits = json::array();
    for (const auto &hh : unitSet.hits)
      unitHits.push_back({{"meme", hh.memeId}, {"weight", hh.weight},
                          {"conf", hh.confidence},
                          {"span", {hh.spanBegin, hh.spanEnd}}});

    /* ---- word gating on this clip (the ASR words, no fabrication) ---- */
    std::string perr;
    const std::vector<WordSpan> words =
        parseAsrWordsJson(c.value("asrWords", json::object()).dump(), &perr);
    json wordRows = json::array();
    for (const auto &w : words) {
      WordScore ws;
      ws.clip = name;
      ws.group = group;
      ws.word = w.text;
      ws.startMs = w.startMs;
      ws.endMs = w.endMs;
      ws.score = wordSpanScore(frames, w.startMs, w.endMs);
      wordScores.push_back(ws);
      wordRows.push_back({{"word", w.text},
                          {"start_ms", w.startMs},
                          {"end_ms", w.endMs},
                          {"score", ws.score}});
    }
    GateOptions gopt;
    gopt.enabled = true;
    gopt.minSpeech = 0.50;
    const GateResult gate = gateWords(words, frames, gopt);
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

    /* ---- product seam: decomposeAudioUnit on the same bytes ---- */
    std::vector<std::uint8_t> clipBytes;
    json seam = json::object();
    if (readBytes((fs::path(root) / rel).string(), clipBytes)) {
      const AudioEnvUnitResult seamRes = decomposeAudioUnit(
          clipBytes, "audio/wav", cfg,
          c.value("asrWords", json::object()).dump(), dec.get());
      seam = {{"ok", seamRes.ok},
              {"error", seamRes.error},
              {"frames", seamRes.frames},
              {"rowDim", seamRes.rowDim},
              {"rows", seamRes.rows.size()},
              {"memeHits", seamRes.memeSet.hits.size()},
              {"topMeme", seamRes.memeSet.hits.empty()
                              ? std::string()
                              : seamRes.memeSet.hits.front().memeId},
              {"gateMode", seamRes.gate.mode},
              {"gatingRate", seamRes.gate.gatingRate},
              {"statsHasMeanSpeechMerged",
               seamRes.statsJson.find("meanSpeechMerged") != std::string::npos},
              {"matchesDirectFrames", seamRes.frames == frames.size()},
              {"matchesDirectRows", seamRes.rows.size() == rows.size()},
              {"matchesDirectGate",
               seamRes.gate.wordsSuppressed == gate.wordsSuppressed}};
    }

    json firstFrames = json::array();
    for (std::size_t i = 0; i < std::min<std::size_t>(3, frames.size()); ++i) {
      json st = json::array();
      for (float v : frames[i].state) st.push_back(v);
      json pr = json::array();
      for (std::size_t q = 0; q < nc; ++q) pr.push_back(frames[i].probs[q]);
      firstFrames.push_back(
          {{"t_ms", frames[i].timeMs},
           {"state", st},
           {"probs", pr},
           {"topClass", info.classes[static_cast<std::size_t>(frames[i].topClass)]}});
    }

    json cj = {{"name", name},
               {"group", group},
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
               {"meanSpeechMerged", stats["meanSpeechMerged"]},
               {"topClassCounts", stats["topClassCounts"]},
               {"meanClassProbs", stats["meanClassProbs"]},
               {"expectedClassDominance",
                frames.empty() ? 0.0
                               : static_cast<double>(dom) /
                                     static_cast<double>(frames.size())},
               {"distinctTopMemes", topMemes},
               {"unitSetHits", unitHits},
               {"unitSetTop",
                unitSet.hits.empty() ? std::string() : unitSet.hits.front().memeId},
               {"firstFrames", firstFrames},
               {"gateSweep", sweep},
               {"productSeam", seam},
               {"wordScores", wordRows},
               {"wordGate", {{"mode", gate.mode},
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
    std::cout << "[probe] clip " << name << " (" << group << "): frames="
              << frames.size() << " rows=" << rows.size() << " dim=" << rowWidth
              << " hitCov=" << fnum(cj["hitCoverage"].get<double>())
              << " meanSpeechMerged="
              << fnum(cj["meanSpeechMerged"].get<double>())
              << " dominance(" << expect << ")="
              << fnum(cj["expectedClassDominance"].get<double>()) << " gate@0.5="
              << gate.kept.size() << "/" << gate.wordsIn << "\n";
  }

  /* ---------------- 6b. gating separability --------------------------- */
  json gating = json::object();
  {
    std::vector<double> trueScores, musicScores;
    for (const auto &w : wordScores) {
      if (w.group == "true") trueScores.push_back(w.score);
      else if (w.group == "music") musicScores.push_back(w.score);
    }
    const GroupStats t = groupStats(trueScores);
    const GroupStats m = groupStats(musicScores);
    const double diff = t.mean - m.mean;
    const double se =
        (t.n > 1 && m.n > 1)
            ? std::sqrt(t.variance / static_cast<double>(t.n) +
                        m.variance / static_cast<double>(m.n))
            : 0.0;
    const double ciLow = diff - kZ95 * se;
    const double ciHigh = diff + kZ95 * se;
    const double z = se > 0.0 ? diff / se : 0.0;
    const double pOneSided = 0.5 * (1.0 - std::erf(z / std::sqrt(2.0)));

    json sweep = json::array();
    double bestBal = -1.0;
    json best;
    json bestFeasible;
    bool anyFeasible = false;
    for (int i = 1; i < 20; ++i) {
      const double th = 0.05 * static_cast<double>(i);
      std::size_t keptTrue = 0, keptMusic = 0;
      for (double s : trueScores) keptTrue += (s >= th) ? 1 : 0;
      for (double s : musicScores) keptMusic += (s >= th) ? 1 : 0;
      const double kt = trueScores.empty()
                            ? 0.0
                            : static_cast<double>(keptTrue) /
                                  static_cast<double>(trueScores.size());
      const double km = musicScores.empty()
                            ? 0.0
                            : static_cast<double>(keptMusic) /
                                  static_cast<double>(musicScores.size());
      const double bal = 0.5 * (kt + (1.0 - km));
      json row = {{"minSpeech", th},
                  {"trueKeptRate", kt},
                  {"musicKeptRate", km},
                  {"musicSuppressedRate", 1.0 - km},
                  {"balancedAccuracy", bal},
                  {"meets75_75", kt >= 0.75 && (1.0 - km) >= 0.75}};
      sweep.push_back(row);
      if (bal > bestBal) {
        bestBal = bal;
        best = row;
      }
      if (kt >= 0.75 && (1.0 - km) >= 0.75 && !anyFeasible) {
        anyFeasible = true;
        bestFeasible = row;
      }
    }

    /* compare against the exporter's reference per-word table */
    double maxWordScoreDiff = 0.0;
    std::size_t compared = 0;
    double refTrueMean = 0.0, refMusicMean = 0.0;
    if (eval.contains("referenceWordScores") &&
        eval["referenceWordScores"].is_array()) {
      const auto &refRows = eval["referenceWordScores"];
      for (std::size_t i = 0; i < refRows.size() && i < wordScores.size(); ++i) {
        const double rs = refRows[i].value("score", 0.0);
        maxWordScoreDiff =
            std::max(maxWordScoreDiff, std::abs(rs - wordScores[i].score));
        ++compared;
      }
      std::vector<double> rt, rm;
      for (const auto &r : refRows) {
        const std::string g = r.value("group", std::string());
        if (g == "true") rt.push_back(r.value("score", 0.0));
        else if (g == "music") rm.push_back(r.value("score", 0.0));
      }
      if (!rt.empty()) refTrueMean = groupStats(rt).mean;
      if (!rm.empty()) refMusicMean = groupStats(rm).mean;
    }

    const bool ciOk = ciLow > 0.0 && t.n > 1 && m.n > 1;
    const bool keepOk = anyFeasible || (best.contains("trueKeptRate") &&
                                        best["trueKeptRate"].get<double>() >= 0.75);
    const bool suppressOk =
        anyFeasible || (best.contains("musicSuppressedRate") &&
                        best["musicSuppressedRate"].get<double>() >= 0.75);
    gating = {{"trueWords", t.n},
              {"musicWords", m.n},
              {"trueMean", t.mean},
              {"musicMean", m.mean},
              {"difference", diff},
              {"trueVariance", t.variance},
              {"musicVariance", m.variance},
              {"trueMin", t.min},
              {"trueMax", t.max},
              {"musicMin", m.min},
              {"musicMax", m.max},
              {"welchSE", se},
              {"ci95Low", ciLow},
              {"ci95High", ciHigh},
              {"ciMethod", "normal approximation, Welch SE, z=1.959963984540054"},
              {"zScore", z},
              {"pOneSided", pOneSided},
              {"sweep", sweep},
              {"bestByBalancedAccuracy", best},
              {"bestFeasible", bestFeasible},
              {"acceptance", {{"ciLowGtZero", ciOk},
                              {"trueKeptGe75", keepOk},
                              {"musicSuppressedGe75", suppressOk},
                              {"all", ciOk && anyFeasible}}},
              {"referenceTrueMean", refTrueMean},
              {"referenceMusicMean", refMusicMean},
              {"referenceDiff", refTrueMean - refMusicMean},
              {"referenceWordsCompared", compared},
              {"maxAbsWordScoreDiffVsReference", maxWordScoreDiff}};

    std::cout << "[probe] GATING: true(n=" << t.n << ") mean=" << fnum(t.mean)
              << "  music(n=" << m.n << ") mean=" << fnum(m.mean)
              << "  diff=" << fnum(diff) << "  CI95=[" << fnum(ciLow) << ", "
              << fnum(ciHigh) << "]  refDiff=" << fnum(refTrueMean - refMusicMean)
              << "  maxAbsWordScoreDiff=" << fnum(maxWordScoreDiff) << "\n";
    std::cout << "[probe]   threshold  trueKept  musicSuppressed  balAcc\n";
    for (const auto &r : sweep)
      std::cout << "[probe]      " << std::fixed << std::setprecision(2)
                << r["minSpeech"].get<double>() << "       "
                << std::setprecision(3) << r["trueKeptRate"].get<double>()
                << "        " << r["musicSuppressedRate"].get<double>() << "     "
                << r["balancedAccuracy"].get<double>() << std::defaultfloat
                << (r["meets75_75"].get<bool>() ? "  <== 75/75" : "") << "\n";
    std::cout << "[probe]   ACCEPTANCE: CI_low>0="
              << (ciOk ? "true" : "false") << " trueKept>=0.75="
              << (keepOk ? "true" : "false") << " musicSuppressed>=0.75="
              << (suppressOk ? "true" : "false") << " (75/75 feasible="
              << (anyFeasible ? "true" : "false") << ")\n";
  }
  out["gating"] = gating;

  /* ---------------- fused tuple + IExtractor contract ----------------- */
  const double meanHitsAll =
      allFrames ? allHits / static_cast<double>(allFrames) : 0.0;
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
            << " distinctMemes=" << allMemes.size() << " nonDegenerate="
            << ((meanHitsAll > 1.0 && allTopMemes.size() > 1) ? "true" : "false")
            << "\n";

  {
    phoenix::memetic::ExtractorRegistry reg;
    bool registered = reg.registerExtractor(dec);
    auto found = reg.find(dec->id());
    const auto ids = reg.list();
    std::span<const float> span(firstPcm.data(), firstPcm.size());
    auto set =
        found ? found->extract(span, firstPcm.size()) : phoenix::memetic::FrameMemeSet{};
    json hits = json::array();
    for (const auto &h : set.hits)
      hits.push_back({{"meme", h.memeId}, {"w", h.weight}, {"conf", h.confidence},
                      {"modality", h.modality}, {"extractor", h.extractorId},
                      {"span", {h.spanBegin, h.spanEnd}}});
    out["extractorContract"] = {{"registered", registered},
                                {"registeredId", dec->id()},
                                {"foundViaRegistry", static_cast<bool>(found)},
                                {"registryIds", ids},
                                {"extractHits", hits},
                                {"extractHitCount", set.hits.size()},
                                {"partitionOfUnity", set.partitionOfUnity()},
                                {"pouWithinOne", set.partitionOfUnity() <= 1.0 + 1e-9}};
    std::cout << "[probe] IExtractor: registered="
              << (registered ? "true" : "false") << " found="
              << (found ? "true" : "false") << " extractHits=" << set.hits.size()
              << " PoU=" << fnum(set.partitionOfUnity()) << "\n";
  }

  /* ---------------- verdict ------------------------------------------- */
  const json &acc = gating["acceptance"];
  const bool gatingTestable = gating.value("trueWords", std::size_t{0}) > 1 &&
                              gating.value("musicWords", std::size_t{0}) > 1;
  const bool gatingOk =
      gatingTestable ? (acc["ciLowGtZero"].get<bool>() &&
                        acc["trueKeptGe75"].get<bool>() &&
                        acc["musicSuppressedGe75"].get<bool>())
                     : true; /* a manifest without word groups (v1 regression
                                run) cannot test separability; parity still counts */
  const bool accepted = out["allSetsReproduceTo1e3"].get<bool>() && gatingOk;
  out["verdict"] = {{"accepted", accepted},
                    {"parityAllSets", out["allSetsReproduceTo1e3"]},
                    {"gatingTestable", gatingTestable},
                    {"gatingSeparable", acc["ciLowGtZero"]},
                    {"gateKeepsTrueWords", acc["trueKeptGe75"]},
                    {"gateSuppressesMusicWords", acc["musicSuppressedGe75"]}};
  std::cout << "[probe] VERDICT: " << (accepted ? "ACCEPTED" : "NOT ACCEPTED")
            << (gatingTestable ? "" : " (no word groups: gating not testable)")
            << "\n";

  if (!outPath.empty()) {
    std::ofstream f(outPath);
    f << out.dump(1);
    std::cout << "[probe] wrote " << outPath << std::endl;
  } else {
    std::cout << out.dump(1) << std::endl;
  }
  return accepted ? 0 : 1;
}
