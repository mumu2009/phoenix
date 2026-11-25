/* GTest smoke: all 649 v7.0 model deployment configs can be generated and loaded. */

#include "model_deployment.hpp"
#include "video_model.hpp"
#include "audio_model.hpp"
#include "local_onnx.hpp"
#include "test_watchdog.hpp"
#include <gtest/gtest.h>
#include <nlohmann/json.hpp>
#include <filesystem>
#include <fstream>
#include <algorithm>
#include <cstdlib>
#include <set>

namespace fs = std::filesystem;
namespace dep = phoenix::deployment;

namespace {

/* G1 honest oracle helpers (kept local to this TU; the end-to-end matrix test
   has the reporting version with per-model verdict JSON). */
std::string expectedBackend(const dep::ModelDeploymentRecord &rec) {
  if (rec.placement == dep::ModelPlacement::Remote) return "remote";
  if (rec.placement == dep::ModelPlacement::ServerClient) return "server-client";
  if (rec.placement == dep::ModelPlacement::Auto) return "auto";
  return dep::localBackendTypeToString(rec.localBackend);
}

bool honestStatus(const nlohmann::json &s, const dep::ModelDeploymentRecord &rec,
                  bool requireDeclared = false) {
  if (!s.is_object() || s.is_discarded()) return false;
  const std::string expected = expectedBackend(rec);
  const std::string requested = s.value("requestedBackend", std::string());
  const std::string selected = s.value("selectedBackend", std::string());
  const std::string execution = s.value("executionMode", std::string());
  const bool fallbackUsed = s.value("fallbackUsed", false);
  const std::string reason = s.value("reason", std::string());
  if (requested.empty() || selected.empty()) return false;
  /* Declared backend must not be forgotten; a mismatch must be an explicit
     fallback with a reason. */
  if (requested != expected) return false;
  const bool backendOk = phoenix::io::declaredBackendSatisfied(expected, selected);
  if (!backendOk) {
    if (!fallbackUsed || reason.empty()) return false;
  }
  const auto contract = phoenix::io::evaluateReadiness(
      expected, selected, execution, s.value("artifactReady", false),
      s.value("runtimeReady", false), reason, requireDeclared ? 1 : 0);
  return contract.ready && s.value("ready", false) == contract.ready;
}

nlohmann::json readRawConfig(const fs::path &p) {
  std::ifstream in(p, std::ios::binary);
  if (!in) return nlohmann::json::object();
  auto j = nlohmann::json::parse(in, nullptr, false);
  if (j.is_discarded() || !j.is_object()) return nlohmann::json::object();
  return j;
}

}  // namespace

void forceLocalForFeasibility(phoenix::deployment::ModelDeploymentConfig &cfg) {
  auto j = cfg.toJson();
  bool changed = false;
  if (j.contains("vision") && j["vision"].contains("placement") &&
      j["vision"]["placement"] != "local") {
    j["vision"]["placement"] = "local";
    changed = true;
  }
  if (j.contains("speech") && j["speech"].contains("placement") &&
      j["speech"]["placement"] != "local") {
    j["speech"]["placement"] = "local";
    changed = true;
  }
  if (changed) {
    cfg.fromJson(j);
  }
}

class DeploymentMatrixLoadAll : public ::testing::Test {
 protected:
  static fs::path projectRoot() {
    // .../phoenix/tests/gtest/unit/autonomy/test_...cpp
    return fs::path(__FILE__).parent_path().parent_path().parent_path().parent_path().parent_path();
  }

  static std::vector<fs::path> findConfigs() {
    std::vector<fs::path> out;
    fs::path root = projectRoot() / "config" / "deployment_matrix";
    if (!fs::is_directory(root)) return out;
    for (const auto &entry : fs::recursive_directory_iterator(root)) {
      if (entry.is_regular_file() && entry.path().extension() == ".json") {
        out.push_back(entry.path());
      }
    }
    std::sort(out.begin(), out.end());
    return out;
  }

  static void ensureDumped() {
    auto configs = findConfigs();
    if (!configs.empty()) return;
    fs::path root = projectRoot();
    std::string cmd = "python \"" + (root / "tools" / "generate_model_deployment_matrix.py").string() + "\" --dump-all";
    int rc = std::system(cmd.c_str());
    ASSERT_EQ(rc, 0) << "Failed to run generate_model_deployment_matrix.py";
  }
};

TEST_F(DeploymentMatrixLoadAll, AllGeneratedConfigsAreLoadable) {
  ensureDumped();
  auto configs = findConfigs();
  ASSERT_FALSE(configs.empty()) << "config/deployment_matrix is empty";

  size_t loaded = 0;
  for (const auto &p : configs) {
    auto &cfg = phoenix::deployment::ModelDeploymentConfig::instance();
    cfg.reset();
    cfg.load({}, projectRoot().string(), p.string());
    auto j = cfg.toJson();
    EXPECT_FALSE(j.is_discarded()) << "Failed to round-trip " << p;
    ++loaded;
  }
  EXPECT_EQ(loaded, 649u) << "Expected 649 deployment configs";
}

TEST_F(DeploymentMatrixLoadAll, AllGeneratedConfigsAreRunnable) {
  // Deployment matrices can contain remote endpoints, but this test is a
  // smoke test for local fallback.  Force local placement so that a missing
  // remote server does not fail the suite.
  _putenv_s("PHOENIX_TEST_FORCE_LOCAL", "1");

  ensureDumped();
  auto configs = findConfigs();
  ASSERT_FALSE(configs.empty()) << "config/deployment_matrix is empty";

  /* Anti-hang: this test hung shard s07 for the full 2 h batch timeout on
     2026-11-22 inside AudioLocalOnnxModel::status() -> the unbounded
     _popen(python -c "import onnxruntime") + fgets probe (no timeout).  The
     2026-11-25 probe is `probeAudioOnnxPipeline`: one hard-5 s
     subprocess::run per process, cached; the watchdog only guards
     regressions. */
  phoenix_test::DeadlineWatchdog watchdog(
      "DeploymentMatrixLoadAll.AllGeneratedConfigsAreRunnable", 300);

  size_t runnable = 0;
  size_t endToEndRan = 0;
  size_t legacyReady = 0;
  size_t honestReady = 0;
  for (const auto &p : configs) {
    watchdog.setStage(p.filename().string());
    auto &cfg = phoenix::deployment::ModelDeploymentConfig::instance();
    cfg.reset();
    cfg.load({}, projectRoot().string(), p.string());
    forceLocalForFeasibility(cfg);

    auto videoEnc = phoenix::io::createVideoEncoder("video-encoder", 16);
    ASSERT_TRUE(videoEnc) << "video-encoder is null for " << p;
    auto videoEncStatus = videoEnc->status();
    EXPECT_FALSE(videoEncStatus.is_discarded());
    EXPECT_FALSE(videoEncStatus.value("selectedBackend", std::string()).empty())
        << "video-encoder selectedBackend is empty for " << p;

    auto videoDec = phoenix::io::createVideoDecoder("video-encoder", 16);
    ASSERT_TRUE(videoDec) << "video-decoder is null for " << p;
    auto videoDecStatus = videoDec->status();
    EXPECT_FALSE(videoDecStatus.is_discarded());
    EXPECT_FALSE(videoDecStatus.value("selectedBackend", std::string()).empty())
        << "video-decoder selectedBackend is empty for " << p;

    auto audioEnc = phoenix::io::createAudioEncoder("audio-encoder", 8);
    ASSERT_TRUE(audioEnc) << "audio-encoder is null for " << p;
    auto audioEncStatus = audioEnc->status();
    EXPECT_FALSE(audioEncStatus.is_discarded());
    EXPECT_FALSE(audioEncStatus.value("selectedBackend", std::string()).empty())
        << "audio-encoder selectedBackend is empty for " << p;

    auto audioDec = phoenix::io::createAudioDecoder("audio-encoder", 8);
    ASSERT_TRUE(audioDec) << "audio-decoder is null for " << p;
    auto audioDecStatus = audioDec->status();
    EXPECT_FALSE(audioDecStatus.is_discarded());
    EXPECT_FALSE(audioDecStatus.value("selectedBackend", std::string()).empty())
        << "audio-decoder selectedBackend is empty for " << p;

    const bool canRunLocal =
        (videoEncStatus.value("ready", false) && videoDecStatus.value("ready", false) &&
         audioEncStatus.value("ready", false) && audioDecStatus.value("ready", false));
    const bool honest =
        honestStatus(videoEncStatus, cfg.vision()) &&
        honestStatus(videoDecStatus, cfg.vision()) &&
        honestStatus(audioEncStatus, cfg.speech()) &&
        honestStatus(audioDecStatus, cfg.speech());
    if (canRunLocal) ++legacyReady;
    if (honest) ++honestReady;

    if (canRunLocal) {
      // One full encoder/decoder round-trip per run; for CI speed only one
      // configuration is exercised end-to-end, the rest are verified by status.
      if (endToEndRan < 3) {
        std::vector<uint8_t> imageBytes(224 * 224 * 3, 128);
        auto conceptVec = videoEnc->encode(imageBytes, 224, 224, "image/png");
        EXPECT_EQ(static_cast<int>(conceptVec.size()), 16)
            << "video-encoder concept size wrong for " << p << ": " << videoEnc->status().value("error", std::string());
        if (!conceptVec.empty()) {
          auto imageOut = videoDec->decode(conceptVec, "image/png");
          EXPECT_FALSE(imageOut.empty())
              << "video-decoder failed for " << p << ": " << videoDec->status().value("error", std::string());
        }

        std::vector<uint8_t> audioBytes(16000 * 2, 0);
        auto audioConcept = audioEnc->encode(audioBytes, 16000, "audio/pcm");
        EXPECT_EQ(static_cast<int>(audioConcept.size()), 8)
            << "audio-encoder concept size wrong for " << p << ": " << audioEnc->status().value("error", std::string());
        if (!audioConcept.empty()) {
          auto audioOut = audioDec->decode(audioConcept, "audio/pcm", 16000);
          EXPECT_FALSE(audioOut.empty())
              << "audio-decoder failed for " << p << ": " << audioDec->status().value("error", std::string());
        }
        ++endToEndRan;
      }
    }

    ++runnable;
  }
  EXPECT_EQ(runnable, 649u) << "Expected 649 runnable deployment configs";
  EXPECT_LE(honestReady, legacyReady)
      << "Honest oracle cannot exceed the legacy readiness oracle";
  /* Owner directive: all cells honest-ready under the default (fallback
     allowed + reported) policy; false-ready must be 0. */
  EXPECT_EQ(honestReady, 649u)
      << "Every deployment cell must be honest-ready under the default policy; "
      << (649u - honestReady) << " remaining";
  std::cout << "[load-all] legacy ready=" << legacyReady
            << " honest ready=" << honestReady
            << " false-ready=" << (legacyReady - honestReady) << "\n";
}

TEST_F(DeploymentMatrixLoadAll, AllGeneratedConfigsCarryAxisMetadata) {
  ensureDumped();
  auto configs = findConfigs();
  ASSERT_EQ(configs.size(), 649u) << "Expected 649 deployment configs";

  size_t withMetadata = 0;
  std::set<std::string> classes;
  for (const auto &p : configs) {
    const auto j = readRawConfig(p);
    ASSERT_TRUE(j.contains("_metadata")) << "Missing _metadata in " << p;
    const auto &m = j["_metadata"];
    EXPECT_TRUE(m.is_object()) << "_metadata is not an object in " << p;
    for (const char *key : {"current", "gateway", "arch", "connection",
                            "llm_placement", "vision_placement",
                            "speech_placement"}) {
      EXPECT_FALSE(m.value(key, std::string()).empty())
          << "Missing _metadata." << key << " in " << p;
    }
    classes.insert(m.value("llm_placement", std::string("?")) + "/" +
                   m.value("vision_placement", std::string("?")) + "/" +
                   m.value("speech_placement", std::string("?")) + "|" +
                   m.value("arch", std::string("?")) + "|" +
                   m.value("connection", std::string("?")));
    ++withMetadata;
  }
  EXPECT_EQ(withMetadata, 649u);
  EXPECT_GE(classes.size(), 12u)
      << "The matrix should span at least 12 behavioural classes";

  // Sidecar index maps every dump file back to its axes.
  fs::path indexPath = projectRoot() / "config" /
                       "deployment_matrix_metadata_index.json";
  ASSERT_TRUE(fs::is_regular_file(indexPath)) << "Missing " << indexPath;
  const auto idx = readRawConfig(indexPath);
  EXPECT_EQ(idx.value("count", 0), 649);
  ASSERT_TRUE(idx.contains("configs") && idx["configs"].is_object());
  EXPECT_EQ(idx["configs"].size(), 649u);
  for (const auto &p : configs) {
    const auto j = readRawConfig(p);
    const std::string name = p.filename().string();
    ASSERT_TRUE(idx["configs"].contains(name)) << "Index missing " << name;
    EXPECT_EQ(idx["configs"][name], j["_metadata"]) << "Index mismatch " << name;
  }
  // Spot-check the documented mapping: config 0001 is all-local x86_64
  // host/http-json; 0649 is the all-auto default.
  const auto first = readRawConfig(configs.front());
  EXPECT_EQ(first["_metadata"].value("current", std::string()), "host");
  EXPECT_EQ(first["_metadata"].value("arch", std::string()), "x86_64");
  EXPECT_EQ(first["_metadata"].value("connection", std::string()), "http-json");
  const auto last = readRawConfig(configs.back());
  EXPECT_EQ(last["_metadata"].value("llm_placement", std::string()), "auto");
  EXPECT_EQ(last["_metadata"].value("vision_placement", std::string()), "auto");
  EXPECT_EQ(last["_metadata"].value("speech_placement", std::string()), "auto");
}
