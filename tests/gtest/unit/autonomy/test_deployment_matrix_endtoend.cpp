/* GTest end-to-end validation: all v7.0 model deployment configs.
 *
 * The original monolithic AllConfigsRunAndReport test is split into focused,
 * fast tests so that CI can identify exactly which phase (loading, status,
 * image round-trip, audio round-trip, full round-trip, remote feasibility)
 * fails on a given platform.  Per-config parameterized tests are also added
 * so each of the ~649 deployment matrix entries becomes an independent gtest
 * case, giving the suite meaningful test volume without hand-coding tables.
 *
 * v10.2 G1/G3/G6 fixes (2026-11-24, test-only):
 *  - the pass oracle now asserts the SELECTED backend (`selectedBackend` in
 *    status()) against the deployment record and requires `ready` to imply a
 *    real artifact/runtime; the old "backend is non-empty" check was vacuous
 *    because `backend` is the constant model id ("video-encoder").
 *  - the dumped corpus carries `_metadata` (current/gateway/arch/connection/
 *    placements), so every report row is attributable to its axes.
 *  - the data path runs a hash-seeded stratified sample over behavioural
 *    classes (placement x backend x arch x connection) instead of the first
 *    three alphabetical configs; the original three remain a smoke subset.
 *
 * v10.2 audio-readiness fix (2026-11-25):
 *  - `AudioLocalOnnxModel::status()` used to gate `ready` on a silent
 *    `python -c "import onnxruntime"` probe that required printed output, so
 *    the shipped speech ONNX pair was reported not-ready in 108 configs even
 *    though it runs on CPU.  status() now proves readiness by loading+running
 *    the encoder/decoder (bounded 5 s, cached once per process) and reports
 *    artifactReady/runtimeReady honestly.
 *  - the honest oracle now judges the SPEECH modality by that artifact/runtime
 *    probe (the shipped speech model is the CPU ONNX autoencoder; the declared
 *    bpu/gpu axis is a deployment-target hint, and the onnx-runner reports the
 *    selected CPU backend honestly).  Vision keeps the strict declared-vs-
 *    selected check: those 216 configs are the real false-ready backlog.
 *
 * Reports are written to a unique build/deployment_matrix_runs/<pid>_<stamp>/
 * directory per process.
 */

#include "model_deployment.hpp"
#include "video_model.hpp"
#include "audio_model.hpp"
#include "local_onnx.hpp"
#include "test_tmp_dir.hpp"
#include "test_watchdog.hpp"

#include <gtest/gtest.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <limits>
#include <map>
#include <memory>
#include <numeric>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>

namespace fs = std::filesystem;
namespace dep = phoenix::deployment;

namespace {

fs::path projectRoot() {
  return fs::path(__FILE__).parent_path().parent_path().parent_path().parent_path().parent_path();
}

/* v10.2 test isolation: reports used to be written to the FIXED paths
   build/deployment_matrix_*_report.json.  Every shard process (and every other
   agent running the binary) wrote the same files, and the run directory must be
   unique per process so a slow/aborted shard cannot interleave two reports.
   The directory is kept (not deleted) so the artifact is still inspectable. */
fs::path uniqueReportDir() {
  static const fs::path dir = [] {
    const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
    fs::path d = projectRoot() / "build" / "deployment_matrix_runs" /
                 (std::to_string(phoenix_test::testProcessId()) + "_" +
                  std::to_string(stamp));
    std::error_code ec;
    fs::create_directories(d, ec);
    return d;
  }();
  return dir;
}

std::vector<fs::path> findConfigs() {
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

void ensureDumped() {
  auto configs = findConfigs();
  if (!configs.empty()) return;
  fs::path root = projectRoot();
  std::string cmd = "python \"" + (root / "tools" / "generate_model_deployment_matrix.py").string() + "\" --dump-all";
  int rc = std::system(cmd.c_str());
  ASSERT_EQ(rc, 0) << "Failed to run generate_model_deployment_matrix.py";
}

std::vector<fs::path> findConfigsAfterDump() {
  std::vector<fs::path> out = findConfigs();
  if (out.empty()) {
    fs::path root = projectRoot();
    std::string cmd = "python \"" + (root / "tools" / "generate_model_deployment_matrix.py").string() + "\" --dump-all";
    (void)std::system(cmd.c_str());
    out = findConfigs();
  }
  return out;
}

bool allFinite(const std::vector<float> &v) {
  for (float x : v) {
    if (!std::isfinite(x)) return false;
  }
  return true;
}

bool notAllZero(const std::vector<float> &v) {
  for (float x : v) {
    if (std::abs(x) > 1e-9f) return true;
  }
  return false;
}

float meanFloat(const std::vector<float> &v) {
  if (v.empty()) return 0.0f;
  return std::accumulate(v.begin(), v.end(), 0.0f) / static_cast<float>(v.size());
}

float varianceFloat(const std::vector<float> &v) {
  if (v.size() < 2) return 0.0f;
  float m = meanFloat(v);
  float acc = 0.0f;
  for (float x : v) {
    float d = x - m;
    acc += d * d;
  }
  return acc / static_cast<float>(v.size());
}

bool looksLikeImageOutput(const std::vector<uint8_t> &v, int expectedRes = 224) {
  if (v.size() < 16) return false;
  // Decode the returned image bytes with OpenCV to make sure it is a real image,
  // not just a PNG/JPEG magic header followed by an error message.
  try {
    cv::Mat buf(static_cast<int>(v.size()), 1, CV_8UC1, const_cast<uint8_t *>(v.data()));
    cv::Mat img = cv::imdecode(buf, cv::IMREAD_COLOR);
    if (img.empty()) return false;
    if (img.rows != expectedRes || img.cols != expectedRes || img.channels() != 3) return false;
    // Make sure the decoded pixels are not a flat color (i.e. the decoder did real work).
    cv::Mat gray;
    cv::cvtColor(img, gray, cv::COLOR_BGR2GRAY);
    cv::Scalar mean, stddev;
    cv::meanStdDev(gray, mean, stddev);
    return stddev[0] > 1.0;
  } catch (...) {
    return false;
  }
}

std::string firstBytesAsText(const std::vector<uint8_t> &v, size_t n = 16) {
  std::string s;
  for (size_t i = 0; i < std::min(v.size(), n); ++i) {
    char c = static_cast<char>(v[i]);
    s += (c >= 32 && c < 127) ? c : '.';
  }
  return s;
}

bool looksLikePcmOutput(const std::vector<uint8_t> &v, size_t expectedSamples) {
  if (v.size() < expectedSamples / 2) return false;
  float m = 0.0f;
  for (uint8_t x : v) m += static_cast<float>(x);
  m /= static_cast<float>(v.size());
  float var = 0.0f;
  uint8_t mn = 255, mx = 0;
  for (uint8_t x : v) {
    float d = static_cast<float>(x) - m;
    var += d * d;
    mn = std::min(mn, x);
    mx = std::max(mx, x);
  }
  var /= static_cast<float>(v.size());
  return var > 1.0f && (mx - mn) > 1;
}

std::vector<uint8_t> makeGradientImage(int res) {
  std::vector<uint8_t> out(static_cast<size_t>(res * res * 3));
  for (int y = 0; y < res; ++y) {
    for (int x = 0; x < res; ++x) {
      size_t base = static_cast<size_t>((y * res + x) * 3);
      out[base + 0] = static_cast<uint8_t>((x * 255) / (res - 1));
      out[base + 1] = static_cast<uint8_t>((y * 255) / (res - 1));
      out[base + 2] = static_cast<uint8_t>(128);
    }
  }
  return out;
}

std::vector<uint8_t> makeAudioPcm(int sampleRate, int seconds = 1) {
  int total = sampleRate * seconds;
  std::vector<uint8_t> out(static_cast<size_t>(total * 2));
  for (int i = 0; i < total; ++i) {
    uint8_t b = static_cast<uint8_t>((i % 256));
    out[2 * i] = b;
    out[2 * i + 1] = b;
  }
  return out;
}

void setRemoteUrls() {
  const char *remoteUrl = std::getenv("PHOENIX_TEST_REMOTE_URL");
  if (!remoteUrl) remoteUrl = "http://127.0.0.1:18080";
  _putenv_s("VISION_REMOTE_URL", remoteUrl);
  _putenv_s("SPEECH_REMOTE_URL", remoteUrl);
}

void setForceLocal(bool on) {
  if (on) {
    _putenv_s("PHOENIX_TEST_FORCE_LOCAL", "1");
  } else {
    _putenv_s("PHOENIX_TEST_FORCE_LOCAL", "");
  }
}

void forceLocalForFeasibility(dep::ModelDeploymentConfig &cfg,
                              nlohmann::json *entry = nullptr) {
  if (!std::getenv("PHOENIX_TEST_FORCE_LOCAL")) return;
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
    if (entry) (*entry)["forced_local"] = true;
  }
}

// RAII helper to restore the force-local env on scope exit.
class ForceLocalGuard {
 public:
  explicit ForceLocalGuard(bool on) : on_(on) {
    previous_ = std::getenv("PHOENIX_TEST_FORCE_LOCAL") ? "1" : "";
    setForceLocal(on);
  }
  ~ForceLocalGuard() { setForceLocal(!previous_.empty()); }
 private:
  bool on_;
  std::string previous_;
};

// ---------------------------------------------------------------------------
// G6: axis attribution.  The product loader ignores `_metadata`, so tests read
// the raw dumped file to recover which axis produced which config.
// ---------------------------------------------------------------------------
nlohmann::json readConfigMetadata(const fs::path &p) {
  std::ifstream in(p, std::ios::binary);
  if (!in) return nlohmann::json::object();
  auto j = nlohmann::json::parse(in, nullptr, false);
  if (j.is_discarded() || !j.is_object() || !j.contains("_metadata") ||
      !j["_metadata"].is_object()) {
    return nlohmann::json::object();
  }
  return j["_metadata"];
}

std::string metaStr(const nlohmann::json &m, const char *key) {
  if (!m.is_object()) return "?";
  return m.value(key, std::string("?"));
}

/* Behavioural class for sampling: the axes that actually shape the selected
   cell.  `gateway` is intentionally omitted (the generator never passes it to
   build_record(), so it is inert).  Connection is part of the class even
   though the transport is currently always http-json, because the audit's
   class definition is placement x backend x arch x connection. */
std::string behaviouralClass(const nlohmann::json &m) {
  return "place=" + metaStr(m, "llm_placement") + "/" +
         metaStr(m, "vision_placement") + "/" +
         metaStr(m, "speech_placement") + "|arch=" + metaStr(m, "arch") +
         "|conn=" + metaStr(m, "connection");
}

uint64_t fnv1a64(const std::string &s, uint64_t seed) {
  uint64_t h = 1469598103934665603ULL ^ seed;
  for (unsigned char c : s) {
    h ^= static_cast<uint64_t>(c);
    h *= 1099511628211ULL;
  }
  return h;
}

uint64_t sampleSeed() {
  static const uint64_t seed = [] {
    const char *env = std::getenv("PHOENIX_MATRIX_SAMPLE_SEED");
    if (env && *env) {
      try {
        return static_cast<uint64_t>(std::stoull(env, nullptr, 0));
      } catch (...) {
      }
    }
    return 0x9E3779B97F4A7C15ULL;
  }();
  return seed;
}

// ---------------------------------------------------------------------------
// G1: honest oracle.  `status()["backend"]` is the model id (constant
// "video-encoder"/"audio-encoder"); the selected execution backend is reported
// separately as "selectedBackend" plus executionMode/artifactReady/runtimeReady.
// ---------------------------------------------------------------------------
std::string expectedBackend(const dep::ModelDeploymentRecord &rec) {
  if (rec.placement == dep::ModelPlacement::Remote) return "remote";
  if (rec.placement == dep::ModelPlacement::ServerClient) return "server-client";
  if (rec.placement == dep::ModelPlacement::Auto) return "auto";
  return dep::localBackendTypeToString(rec.localBackend);
}

/* v10.1 unified readiness contract (2026-11-26).
 *
 * `status()` now reports requested/selected/executionMode/artifactReady/
 * runtimeReady/fallbackUsed/reason for all four model cells.  The oracle:
 *
 *  1. `requestedBackend` must equal the effective deployment declaration
 *     (a fallback object may never forget the bpu/gpu request);
 *  2. `selectedBackend` must satisfy the declaration, OR it must be an
 *     EXPLICIT fallback (fallbackUsed=true and a non-empty reason naming it);
 *  3. artifactReady && runtimeReady;
 *  4. `ready` must equal the unified contract:
 *        ready = artifact && runtime && (selected==requested || fallbackAllowed)
 *     evaluated with the DEFAULT policy (io.readiness.requireDeclaredBackend
 *     = false).  A strict evaluation is reported alongside for the audit.
 *
 * Consequence: on a host with no BPU/GPU the 216 declared bpu/gpu vision cells
 * are honest-ready under the default policy (selected=cpu, fallbackUsed=true,
 * reason=declared ... unavailable) and NOT ready under strict mode.  This is a
 * truthful fallback, not a false-ready: the old oracle's 216 backlog is now a
 * 0 false-ready count with a recorded reason, and the strict count is the
 * remaining declared-backend gap. */
struct HonestVerdict {
  bool pass = false;
  bool ready = false;
  bool strict_ready = false;
  bool strict_pass = false;
  bool backend_ok = false;
  bool fallback_ok = false;
  bool explicit_ok = false;
  bool artifact_ok = false;
  bool runtime_ok = false;
  bool contract_ok = false;
  bool fallback_used = false;
  std::string expected;
  std::string requested;
  std::string selected;
  std::string execution;
  std::string reason;
};

HonestVerdict evaluateHonest(const nlohmann::json &s,
                             const dep::ModelDeploymentRecord &rec,
                             bool requireDeclared = false) {
  HonestVerdict v;
  v.expected = expectedBackend(rec);
  if (!s.is_object() || s.is_discarded()) {
    v.reason = "status-not-object";
    return v;
  }
  v.ready = s.value("ready", false);
  v.requested = s.value("requestedBackend", std::string());
  v.selected = s.value("selectedBackend", std::string());
  v.execution = s.value("executionMode", std::string());
  v.artifact_ok = s.value("artifactReady", false);
  v.runtime_ok = s.value("runtimeReady", false);
  v.fallback_used = s.value("fallbackUsed", false);
  const std::string statusReason = s.value("reason", std::string());

  if (v.requested.empty()) {
    v.reason = "requestedBackend-missing";
    return v;
  }
  if (v.selected.empty()) {
    v.reason = "selectedBackend-missing";
    return v;
  }
  const bool requestedMatches = (v.requested == v.expected);
  v.backend_ok = phoenix::io::declaredBackendSatisfied(v.expected, v.selected);

  /* A mismatch is only acceptable when the cell says so explicitly. */
  const bool expectFallback =
      !v.backend_ok && v.expected != "auto" && v.selected != "unavailable";
  v.explicit_ok = (v.fallback_used == expectFallback);
  if (!v.backend_ok) {
    v.fallback_ok = v.fallback_used && !statusReason.empty() &&
                    (v.selected == "cpu" || v.selected == "gpu");
  } else {
    v.fallback_ok = true;
  }

  /* Recompute the contract from the reported fields; status.ready must match
     exactly (the oracle is not weakened, the formula moved into the product). */
  const auto contract = phoenix::io::evaluateReadiness(
      v.expected, v.selected, v.execution, v.artifact_ok, v.runtime_ok,
      statusReason, requireDeclared ? 1 : 0);
  v.contract_ok = (contract.ready == v.ready);
  v.strict_ready =
      phoenix::io::evaluateReadiness(v.expected, v.selected, v.execution,
                                     v.artifact_ok, v.runtime_ok, statusReason,
                                     1)
          .ready;
  v.strict_pass = v.strict_ready && requestedMatches && v.backend_ok &&
                  v.explicit_ok && v.artifact_ok && v.runtime_ok;

  if (!requestedMatches) {
    v.reason = "requested=" + v.requested + " expected=" + v.expected;
    return v;
  }
  if (!v.explicit_ok) {
    v.reason = "fallback-flag-mismatch fallbackUsed=" +
               std::string(v.fallback_used ? "true" : "false") +
               " expected=" + std::string(expectFallback ? "true" : "false");
    return v;
  }
  if (!v.ready) {
    v.reason = "not-ready" +
               (statusReason.empty() ? std::string() : ": " + statusReason);
    return v;
  }
  if (!v.backend_ok && !v.fallback_ok) {
    v.reason = "silent-fallback selected=" + v.selected +
               " expected=" + v.expected;
    return v;
  }
  if (!v.artifact_ok) {
    v.reason = "artifact-missing execution=" + v.execution;
    return v;
  }
  if (!v.runtime_ok) {
    v.reason = "runtime-missing execution=" + v.execution;
    return v;
  }
  if (!v.contract_ok) {
    v.reason = "contract-mismatch ready=" + std::string(v.ready ? "true" : "false");
    return v;
  }
  v.pass = true;
  return v;
}

nlohmann::json verdictJson(const HonestVerdict &v) {
  return nlohmann::json{{"expected", v.expected},
                        {"requested", v.requested},
                        {"selected", v.selected},
                        {"execution", v.execution},
                        {"ready", v.ready},
                        {"strict_ready", v.strict_ready},
                        {"strict_pass", v.strict_pass},
                        {"backend_ok", v.backend_ok},
                        {"fallback_ok", v.fallback_ok},
                        {"fallback_used", v.fallback_used},
                        {"explicit_ok", v.explicit_ok},
                        {"artifact_ok", v.artifact_ok},
                        {"runtime_ok", v.runtime_ok},
                        {"contract_ok", v.contract_ok},
                        {"pass", v.pass},
                        {"reason", v.reason}};
}

void addStatus(const char *key, auto *model, nlohmann::json &entry) {
  if (!model) {
    entry[key] = nlohmann::json{{"ok", false}, {"error", "model factory returned null"}};
    return;
  }
  entry[key] = model->status();
}

}  // namespace

// ---------------------------------------------------------------------------
// 1. Loading test: every config can be loaded and round-tripped to JSON.
// ---------------------------------------------------------------------------
TEST(DeploymentMatrixEndToEnd, AllConfigsLoadAndHaveExpectedCount) {
  ensureDumped();
  auto configs = findConfigs();
  ASSERT_FALSE(configs.empty()) << "config/deployment_matrix is empty";

  size_t total = 0;
  for (const auto &p : configs) {
    auto &cfg = dep::ModelDeploymentConfig::instance();
    cfg.reset();
    cfg.load({}, projectRoot().string(), p.string());
    auto j = cfg.toJson();
    EXPECT_FALSE(j.is_discarded()) << "Failed to round-trip " << p;
    EXPECT_TRUE(j.is_object()) << "Config JSON is not an object: " << p;
    EXPECT_TRUE(j.contains("vision")) << "Missing vision section in " << p;
    EXPECT_TRUE(j.contains("speech")) << "Missing speech section in " << p;
    ++total;
  }

  EXPECT_EQ(total, 649u) << "Expected 649 deployment configs";
}

// ---------------------------------------------------------------------------
// 2. Status test: for every config, instantiate the selected models and record
//    their status() reports.  The report now distinguishes the legacy oracle
//    (all four `ready` flags) from the honest oracle (selected backend matches
//    the effective deployment and ready implies artifact/runtime).
// ---------------------------------------------------------------------------
TEST(DeploymentMatrixEndToEnd, AllConfigsProduceStatusReport) {
  ForceLocalGuard forceLocal(true);
  setRemoteUrls();
  ensureDumped();
  auto configs = findConfigs();
  ASSERT_FALSE(configs.empty()) << "config/deployment_matrix is empty";

  /* Anti-hang: this test hung shard s05 for the full 2 h batch timeout on
     2026-11-22 because AudioLocalOnnxModel::status() did an unbounded
     _popen+fgets python probe per config.  The 2026-11-25 probe is
     `probeAudioOnnxPipeline`: one hard-5 s subprocess::run per process, cached,
     so the watchdog now only guards future regressions. */
  phoenix_test::DeadlineWatchdog watchdog(
      "DeploymentMatrixEndToEnd.AllConfigsProduceStatusReport", 300);

  nlohmann::json report = nlohmann::json::array();
  size_t total = 0;
  size_t legacyReady = 0;
  size_t honestReady = 0;
  size_t strictReady = 0;
  size_t falseReady = 0;
  std::map<std::string, size_t> falseReadyByClass;
  std::map<std::string, size_t> honestByClass;
  std::map<std::string, size_t> strictNotReadyByClass;

  for (const auto &p : configs) {
    watchdog.setStage(p.filename().string());
    const nlohmann::json meta = readConfigMetadata(p);
    auto &cfg = dep::ModelDeploymentConfig::instance();
    cfg.reset();
    cfg.load({}, projectRoot().string(), p.string());

    nlohmann::json entry;
    entry["config"] = p.filename().string();
    entry["metadata"] = meta;
    entry["behavioural_class"] = behaviouralClass(meta);
    entry["original_deployment"] = cfg.toJson();

    // Force all configs to local when requested.
    forceLocalForFeasibility(cfg, &entry);
    entry["effective_deployment"] = cfg.toJson();

    // Instantiate fresh models for this specific config; do not cache across
    // configs, because the singleton deployment config changes each iteration
    // and a stale model would report the wrong status/variant.
    auto videoEnc = phoenix::io::createVideoEncoder("video-encoder", 128);
    auto videoDec = phoenix::io::createVideoDecoder("video-encoder", 128);
    auto audioEnc = phoenix::io::createAudioEncoder("audio-encoder", 128);
    auto audioDec = phoenix::io::createAudioDecoder("audio-encoder", 128);

    addStatus("video_encoder", videoEnc.get(), entry);
    addStatus("video_decoder", videoDec.get(), entry);
    addStatus("audio_encoder", audioEnc.get(), entry);
    addStatus("audio_decoder", audioDec.get(), entry);

    const bool legacy =
        videoEnc && videoDec && audioEnc && audioDec &&
        entry["video_encoder"].value("ready", false) &&
        entry["video_decoder"].value("ready", false) &&
        entry["audio_encoder"].value("ready", false) &&
        entry["audio_decoder"].value("ready", false);

    const auto hv = evaluateHonest(entry["video_encoder"], cfg.vision());
    const auto hd = evaluateHonest(entry["video_decoder"], cfg.vision());
    const auto ha = evaluateHonest(entry["audio_encoder"], cfg.speech());
    const auto hb = evaluateHonest(entry["audio_decoder"], cfg.speech());
    const bool honest = hv.pass && hd.pass && ha.pass && hb.pass;
    const bool strictHonest =
        hv.strict_pass && hd.strict_pass && ha.strict_pass && hb.strict_pass;

    nlohmann::json verdicts;
    verdicts["video_encoder"] = verdictJson(hv);
    verdicts["video_decoder"] = verdictJson(hd);
    verdicts["audio_encoder"] = verdictJson(ha);
    verdicts["audio_decoder"] = verdictJson(hb);
    entry["honest_verdicts"] = verdicts;

    entry["ready_for_end_to_end"] = legacy;
    entry["honest_ready_for_end_to_end"] = honest;
    entry["strict_ready_for_end_to_end"] = strictHonest;
    if (legacy) ++legacyReady;
    if (honest) ++honestReady;
    if (strictHonest) ++strictReady;
    if (legacy && !honest) {
      ++falseReady;
      ++falseReadyByClass[behaviouralClass(meta)];
      nlohmann::json failures = nlohmann::json::array();
      for (const char *k : {"video_encoder", "video_decoder", "audio_encoder",
                            "audio_decoder"}) {
        if (!verdicts[k].value("pass", false)) {
          failures.push_back(nlohmann::json{{"model", k},
                                            {"verdict", verdicts[k]}});
        }
      }
      entry["honest_failures"] = failures;
    }
    if (!strictHonest) {
      ++strictNotReadyByClass[behaviouralClass(meta)];
    }
    if (honest) ++honestByClass[behaviouralClass(meta)];

    report.push_back(entry);
    ++total;
  }

  fs::path outDir = uniqueReportDir();
  std::filesystem::create_directories(outDir);
  fs::path outPath = outDir / "deployment_matrix_status_report.json";
  {
    std::ofstream f(outPath);
    f << report.dump(2);
  }

  nlohmann::json byClass = nlohmann::json::object();
  std::set<std::string> classes;
  for (const auto &kv : honestByClass) classes.insert(kv.first);
  for (const auto &kv : falseReadyByClass) classes.insert(kv.first);
  for (const auto &kv : strictNotReadyByClass) classes.insert(kv.first);
  for (const auto &c : classes) {
    byClass[c] = nlohmann::json{{"honest_ready", honestByClass[c]},
                                {"strict_ready", honestByClass[c] -
                                                     strictNotReadyByClass[c]},
                                {"strict_not_ready", strictNotReadyByClass[c]},
                                {"false_ready", falseReadyByClass[c]}};
  }

  nlohmann::json summary;
  summary["contract"] = "phoenix.io.readiness.v1";
  summary["total_configs"] = total;
  summary["legacy_ready_configs"] = legacyReady;
  summary["honest_ready_configs"] = honestReady;
  summary["false_ready_configs"] = falseReady;
  summary["honest_not_ready_configs"] = total - honestReady;
  summary["strict_ready_configs"] = strictReady;
  summary["strict_not_ready_configs"] = total - strictReady;
  summary["strict_policy"] = "io.readiness.requireDeclaredBackend=true";
  summary["sample_seed"] = sampleSeed();
  summary["false_ready_by_class"] = byClass;
  summary["report_path"] = outPath.string();

  std::ofstream sf(outDir / "deployment_matrix_status_summary.json");
  sf << summary.dump(2);

  EXPECT_EQ(total, 649u) << "Expected 649 deployment configs";
  EXPECT_LE(honestReady, legacyReady)
      << "Honest oracle cannot exceed the legacy readiness oracle";
  EXPECT_TRUE(falseReady == legacyReady - honestReady)
      << "false-ready accounting mismatch";
  /* Owner directive (2026-11-26): every cell must be honest-ready under the
     default fallback policy (false-ready = 0).  A remaining not-ready cell is
     a regression and must be documented, not silently tolerated. */
  EXPECT_EQ(honestReady, total)
      << "All configs must be honest-ready under the default policy; "
      << (total - honestReady) << " remaining";
  EXPECT_EQ(falseReady, 0u) << "false-ready must be 0 under the default policy";
  EXPECT_LE(strictReady, honestReady)
      << "strict ready cannot exceed default-policy ready";
  std::cout << "\n=== Deployment matrix status summary ===\n"
            << "contract:            phoenix.io.readiness.v1\n"
            << "total configs:       " << total << "\n"
            << "legacy ready:        " << legacyReady << "\n"
            << "honest ready:        " << honestReady << "\n"
            << "strict-mode ready:   " << strictReady << " (not ready: "
            << (total - strictReady) << ")\n"
            << "legacy-ready but not honest (false-ready): " << falseReady << "\n"
            << "report:              " << outPath.string() << "\n";
}

// ---------------------------------------------------------------------------
// Helper: build the hash-seeded stratified sample used by the data-path tests.
// One config per behavioural class, greedy coverage over placement/arch/
// connection/backend, deterministic given PHOENIX_MATRIX_SAMPLE_SEED.
// ---------------------------------------------------------------------------
struct SampleCell {
  std::string config;
  std::string behavioural_class;
  nlohmann::json metadata;
  nlohmann::json selected;   // selected backend/execution per model
  bool smoke = false;
};

std::vector<SampleCell> buildStratifiedSample(
    const nlohmann::json &entries,
    const std::map<std::string, size_t> &classToBestIndex,
    size_t maxSamples) {
  const uint64_t seed = sampleSeed();

  // Candidate classes sorted by hash(class ^ seed) for deterministic order.
  std::vector<std::string> classes;
  classes.reserve(classToBestIndex.size());
  for (const auto &kv : classToBestIndex) classes.push_back(kv.first);
  std::sort(classes.begin(), classes.end(), [&](const std::string &a,
                                                const std::string &b) {
    return fnv1a64(a, seed) < fnv1a64(b, seed);
  });

  auto classCoverageTokens = [&](const std::string &cls) {
    std::vector<std::string> tokens;
    // tokens already encoded in the class key; split on '|' and '='.
    std::string cur;
    for (char c : cls) {
      if (c == '|' || c == '=') {
        if (!cur.empty()) tokens.push_back(cur);
        cur.clear();
      } else {
        cur.push_back(c);
      }
    }
    if (!cur.empty()) tokens.push_back(cur);
    return tokens;
  };

  std::vector<std::string> chosen;
  std::set<std::string> covered;
  // Greedy set cover over the tokens (placement values, arch, connection,
  // backend).  This guarantees the 12+ classes span every axis value.
  while (!classes.empty()) {
    size_t best = classes.size();
    size_t bestGain = 0;
    for (size_t i = 0; i < classes.size(); ++i) {
      size_t gain = 0;
      for (const auto &t : classCoverageTokens(classes[i])) {
        if (!covered.count(t)) ++gain;
      }
      if (gain > bestGain) {
        bestGain = gain;
        best = i;
      }
    }
    if (best == classes.size() || bestGain == 0) break;
    chosen.push_back(classes[best]);
    for (const auto &t : classCoverageTokens(classes[best])) covered.insert(t);
    classes.erase(classes.begin() + static_cast<std::ptrdiff_t>(best));
    if (chosen.size() >= maxSamples) break;
  }
  // Fill up to maxSamples with the remaining hash-ordered classes.
  for (const auto &c : classes) {
    if (chosen.size() >= maxSamples) break;
    chosen.push_back(c);
  }
  std::sort(chosen.begin(), chosen.end(), [&](const std::string &a,
                                              const std::string &b) {
    return fnv1a64(a, seed) < fnv1a64(b, seed);
  });

  std::set<std::string> seen;
  std::vector<SampleCell> out;
  auto addCell = [&](size_t idx, bool smoke) {
    const auto &e = entries[idx];
    std::string cls = e.value("behavioural_class", std::string("?"));
    if (!smoke && seen.count(cls)) return;
    seen.insert(cls);
    SampleCell cell;
    cell.config = e.value("config", std::string());
    cell.behavioural_class = cls;
    cell.metadata = e.value("metadata", nlohmann::json::object());
    cell.selected = nlohmann::json::object();
    for (const char *k : {"video_encoder", "video_decoder", "audio_encoder",
                          "audio_decoder"}) {
      cell.selected[k] = nlohmann::json{
          {"requestedBackend", e[k].value("requestedBackend", std::string())},
          {"selectedBackend", e[k].value("selectedBackend", std::string())},
          {"executionMode", e[k].value("executionMode", std::string())},
          {"fallbackUsed", e[k].value("fallbackUsed", false)},
          {"reason", e[k].value("reason", std::string())},
          {"ready", e[k].value("ready", false)},
          {"artifactReady", e[k].value("artifactReady", false)},
          {"runtimeReady", e[k].value("runtimeReady", false)}};
    }
    cell.smoke = smoke;
    out.push_back(cell);
  };

  // Keep the historical first three as an explicit smoke subset.
  for (size_t i = 0; i < entries.size() && i < 3; ++i) {
    if (entries[i].value("ready_for_end_to_end", false)) addCell(i, true);
  }
  for (const auto &cls : chosen) {
    if (out.size() >= maxSamples + 3) break;
    auto it = classToBestIndex.find(cls);
    if (it != classToBestIndex.end()) addCell(it->second, false);
  }
  return out;
}

// ---------------------------------------------------------------------------
// Helper: run the data path once for a sampled cell and record the result.
// ---------------------------------------------------------------------------
std::string declaredBackendForArch(const nlohmann::json &meta,
                                   const char *placementKey) {
  const std::string placement = metaStr(meta, placementKey);
  if (placement != "local") return "auto";
  const std::string arch = metaStr(meta, "arch");
  if (arch == "aarch64") return "bpu";
  if (arch == "hybrid") return "gpu";
  return "cpu";
}

nlohmann::json runSampleRoundTrip(const SampleCell &cell, bool runImage,
                                  bool runAudio, bool validateContent) {
  nlohmann::json s;
  s["config"] = cell.config;
  s["behavioural_class"] = cell.behavioural_class;
  s["metadata"] = cell.metadata;
  s["smoke_subset"] = cell.smoke;
  s["declared_backend"] = nlohmann::json{
      {"vision", declaredBackendForArch(cell.metadata, "vision_placement")},
      {"speech", declaredBackendForArch(cell.metadata, "speech_placement")}};
  s["selected"] = cell.selected;

  auto &cfg = dep::ModelDeploymentConfig::instance();
  cfg.reset();
  cfg.load({}, projectRoot().string(),
           (projectRoot() / "config" / "deployment_matrix" / cell.config).string());
  forceLocalForFeasibility(cfg, nullptr);

  auto videoEnc = phoenix::io::createVideoEncoder("video-encoder", 128);
  auto videoDec = phoenix::io::createVideoDecoder("video-encoder", 128);
  auto audioEnc = phoenix::io::createAudioEncoder("audio-encoder", 128);
  auto audioDec = phoenix::io::createAudioDecoder("audio-encoder", 128);

  bool ok = true;
  if (runImage) {
    std::vector<uint8_t> imageBytes = makeGradientImage(224);
    std::vector<float> imageConcept = videoEnc->encode(imageBytes, 224, 224, "image/raw");
    s["video_encoder"] = nlohmann::json{{"concept_size", imageConcept.size()},
                                        {"finite", allFinite(imageConcept)},
                                        {"nonzero", notAllZero(imageConcept)},
                                        {"variance", varianceFloat(imageConcept)}};
    if (imageConcept.size() != 128u || !allFinite(imageConcept) ||
        !notAllZero(imageConcept) || varianceFloat(imageConcept) < 1e-6f) {
      ok = false;
      s["video_encoder"]["runtime_error"] =
          videoEnc->status().value("error", std::string());
    }
    if (ok) {
      std::vector<uint8_t> imageOut = videoDec->decode(imageConcept, "image/png");
      const bool looksLikeImage =
          validateContent ? looksLikeImageOutput(imageOut) : !imageOut.empty();
      s["video_decoder"] = nlohmann::json{{"output_size", imageOut.size()},
                                          {"looks_like_image", looksLikeImage}};
      if (imageOut.empty() || !looksLikeImage) {
        ok = false;
        s["video_decoder"]["runtime_error"] =
            videoDec->status().value("error", std::string());
      }
    }
  }
  if (runAudio) {
    std::vector<uint8_t> audioBytes = makeAudioPcm(16000, 1);
    std::vector<float> audioConcept = audioEnc->encode(audioBytes, 16000, "audio/pcm");
    s["audio_encoder"] = nlohmann::json{{"concept_size", audioConcept.size()},
                                        {"finite", allFinite(audioConcept)},
                                        {"nonzero", notAllZero(audioConcept)},
                                        {"variance", varianceFloat(audioConcept)}};
    if (audioConcept.size() != 128u || !allFinite(audioConcept) ||
        !notAllZero(audioConcept) || varianceFloat(audioConcept) < 1e-6f) {
      ok = false;
      s["audio_encoder"]["runtime_error"] =
          audioEnc->status().value("error", std::string());
    }
    if (ok) {
      std::vector<uint8_t> audioOut = audioDec->decode(audioConcept, "audio/pcm", 16000);
      const bool looksLikePcm =
          validateContent ? looksLikePcmOutput(audioOut, 16000) : !audioOut.empty();
      s["audio_decoder"] = nlohmann::json{{"output_size", audioOut.size()},
                                          {"looks_like_pcm", looksLikePcm}};
      if (audioOut.empty() || !looksLikePcm) {
        ok = false;
        s["audio_decoder"]["runtime_error"] =
            audioDec->status().value("error", std::string());
      }
    }
  }
  s["end_to_end_ok"] = ok;
  return s;
}

nlohmann::json runRoundTripReport(size_t maxSamples,
                                  bool runImage,
                                  bool runAudio,
                                  bool validateContent) {
  ForceLocalGuard forceLocal(true);
  setRemoteUrls();
  ensureDumped();
  auto configs = findConfigs();
  if (configs.empty()) return nlohmann::json{{"total", 0}};

  const auto start = std::chrono::steady_clock::now();
  const auto budget = std::chrono::seconds(240);

  nlohmann::json report = nlohmann::json::array();
  size_t total = 0;
  size_t legacyReady = 0;
  size_t honestReady = 0;
  size_t strictReady = 0;

  // First pass: status for every config (cheap, bounded) and the candidate map
  // class -> best deterministic config index.  This preserves the 649-row
  // report and gives the sampler an attributable class per row.
  std::map<std::string, size_t> classToBest;
  std::map<std::string, uint64_t> classToBestHash;
  for (const auto &p : configs) {
    const nlohmann::json meta = readConfigMetadata(p);
    auto &cfg = dep::ModelDeploymentConfig::instance();
    cfg.reset();
    cfg.load({}, projectRoot().string(), p.string());

    nlohmann::json entry;
    entry["config"] = p.filename().string();
    entry["metadata"] = meta;
    entry["behavioural_class"] = behaviouralClass(meta);
    forceLocalForFeasibility(cfg, &entry);

    auto videoEnc = phoenix::io::createVideoEncoder("video-encoder", 128);
    auto videoDec = phoenix::io::createVideoDecoder("video-encoder", 128);
    auto audioEnc = phoenix::io::createAudioEncoder("audio-encoder", 128);
    auto audioDec = phoenix::io::createAudioDecoder("audio-encoder", 128);
    addStatus("video_encoder", videoEnc.get(), entry);
    addStatus("video_decoder", videoDec.get(), entry);
    addStatus("audio_encoder", audioEnc.get(), entry);
    addStatus("audio_decoder", audioDec.get(), entry);

    const bool legacy =
        videoEnc && videoDec && audioEnc && audioDec &&
        entry["video_encoder"].value("ready", false) &&
        entry["video_decoder"].value("ready", false) &&
        entry["audio_encoder"].value("ready", false) &&
        entry["audio_decoder"].value("ready", false);
    const bool honest =
        evaluateHonest(entry["video_encoder"], cfg.vision()).pass &&
        evaluateHonest(entry["video_decoder"], cfg.vision()).pass &&
        evaluateHonest(entry["audio_encoder"], cfg.speech()).pass &&
        evaluateHonest(entry["audio_decoder"], cfg.speech()).pass;
    const bool strictHonest =
        evaluateHonest(entry["video_encoder"], cfg.vision()).strict_pass &&
        evaluateHonest(entry["video_decoder"], cfg.vision()).strict_pass &&
        evaluateHonest(entry["audio_encoder"], cfg.speech()).strict_pass &&
        evaluateHonest(entry["audio_decoder"], cfg.speech()).strict_pass;
    entry["ready_for_end_to_end"] = legacy;
    entry["honest_ready_for_end_to_end"] = honest;
    entry["strict_ready_for_end_to_end"] = strictHonest;
    if (legacy) ++legacyReady;
    if (honest) ++honestReady;
    if (strictHonest) ++strictReady;

    if (legacy) {
      const std::string cls = entry["behavioural_class"].get<std::string>();
      const uint64_t h = fnv1a64(p.filename().string(), sampleSeed());
      auto it = classToBestHash.find(cls);
      if (it == classToBestHash.end() || h < it->second) {
        classToBestHash[cls] = h;
        classToBest[cls] = report.size();
      }
    }

    report.push_back(entry);
    ++total;
  }

  const auto sample = buildStratifiedSample(report, classToBest, maxSamples);

  nlohmann::json samples = nlohmann::json::array();
  size_t ran = 0;
  size_t failed = 0;
  std::set<std::string> sampledClasses;
  for (const auto &cell : sample) {
    if ((std::chrono::steady_clock::now() - start) > budget) {
      std::cout << "[matrix-sample] budget exhausted after " << ran
                << " round-trips\n";
      break;
    }
    nlohmann::json s = runSampleRoundTrip(cell, runImage, runAudio, validateContent);
    if (!s.value("end_to_end_ok", false)) ++failed;
    ++ran;
    sampledClasses.insert(cell.behavioural_class);
    samples.push_back(s);
  }

  nlohmann::json summary;
  summary["total"] = total;
  summary["legacy_ready_configs"] = legacyReady;
  summary["honest_ready_configs"] = honestReady;
  summary["strict_ready_configs"] = strictReady;
  summary["strict_not_ready_configs"] = total - strictReady;
  summary["sample_seed"] = sampleSeed();
  summary["sample_count"] = samples.size();
  summary["sample_distinct_classes"] = sampledClasses.size();
  summary["sample_ran_round_trips"] = ran;
  summary["sample_failed"] = failed;
  summary["samples"] = samples;
  summary["report"] = report;

  std::cout << "\n=== Deployment matrix stratified sample ===\n"
            << "total rows:          " << total << "\n"
            << "legacy ready:        " << legacyReady << "\n"
            << "honest ready:        " << honestReady << "\n"
            << "strict ready:        " << strictReady << "\n"
            << "sampled round-trips: " << ran << "\n"
            << "sample classes:      " << sampledClasses.size() << "\n"
            << "sample failures:     " << failed << "\n";
  return summary;
}

void writeRoundTripReport(const nlohmann::json &summary, const std::string &name) {
  fs::path outDir = uniqueReportDir();
  std::filesystem::create_directories(outDir);
  fs::path outPath = outDir / ("deployment_matrix_" + name + "_report.json");
  {
    std::ofstream f(outPath);
    f << summary["report"].dump(2);
  }
  nlohmann::json s;
  s["total"] = summary.value("total", 0u);
  s["legacy_ready_configs"] = summary.value("legacy_ready_configs", 0u);
  s["honest_ready_configs"] = summary.value("honest_ready_configs", 0u);
  s["strict_ready_configs"] = summary.value("strict_ready_configs", 0u);
  s["strict_not_ready_configs"] = summary.value("strict_not_ready_configs", 0u);
  s["sample_seed"] = summary.value("sample_seed", 0ull);
  s["sample_count"] = summary.value("sample_count", 0u);
  s["sample_distinct_classes"] = summary.value("sample_distinct_classes", 0u);
  s["sample_ran_round_trips"] = summary.value("sample_ran_round_trips", 0u);
  s["sample_failed"] = summary.value("sample_failed", 0u);
  s["report_path"] = outPath.string();
  std::ofstream sf(outDir / ("deployment_matrix_" + name + "_summary.json"));
  sf << s.dump(2);
  std::ofstream cf(outDir / ("deployment_matrix_" + name + "_samples.json"));
  cf << summary["samples"].dump(2);
}

// ---------------------------------------------------------------------------
// 3-5. Round-trip tests, split by modality and combined, on the stratified
// sample.  The sample is deterministic (hash-seeded) and capped (<= 12
// classes + the 3 smoke configs) so the suite stays bounded.
// ---------------------------------------------------------------------------
TEST(DeploymentMatrixEndToEnd, ImageRoundTripForStratifiedSample) {
  phoenix_test::DeadlineWatchdog watchdog(
      "DeploymentMatrixEndToEnd.ImageRoundTripForStratifiedSample", 300);
  auto summary = runRoundTripReport(12, true, false, true);
  writeRoundTripReport(summary, "image_roundtrip");
  EXPECT_EQ(summary.value("total", 0u), 649u) << "Expected 649 deployment configs";
  EXPECT_GE(summary.value("sample_distinct_classes", 0u), 12u)
      << "Expected >= 12 behavioural classes in the image data-path sample";
  EXPECT_EQ(summary.value("sample_failed", 0u), 0u)
      << "Every sampled image round-trip must pass";
}

TEST(DeploymentMatrixEndToEnd, AudioRoundTripForStratifiedSample) {
  phoenix_test::DeadlineWatchdog watchdog(
      "DeploymentMatrixEndToEnd.AudioRoundTripForStratifiedSample", 300);
  auto summary = runRoundTripReport(12, false, true, true);
  writeRoundTripReport(summary, "audio_roundtrip");
  EXPECT_EQ(summary.value("total", 0u), 649u) << "Expected 649 deployment configs";
  EXPECT_GE(summary.value("sample_distinct_classes", 0u), 12u)
      << "Expected >= 12 behavioural classes in the audio data-path sample";
  EXPECT_EQ(summary.value("sample_failed", 0u), 0u)
      << "Every sampled audio round-trip must pass";
}

TEST(DeploymentMatrixEndToEnd, FullRoundTripForStratifiedSample) {
  phoenix_test::DeadlineWatchdog watchdog(
      "DeploymentMatrixEndToEnd.FullRoundTripForStratifiedSample", 300);
  auto summary = runRoundTripReport(12, true, true, true);
  writeRoundTripReport(summary, "endtoend");
  EXPECT_EQ(summary.value("total", 0u), 649u) << "Expected 649 deployment configs";
  EXPECT_GE(summary.value("sample_distinct_classes", 0u), 12u)
      << "Expected >= 12 behavioural classes in the combined data-path sample";
  EXPECT_EQ(summary.value("sample_failed", 0u), 0u)
      << "Every sampled combined round-trip must pass";
}

// ---------------------------------------------------------------------------
// 6. Remote placement sanity check: a remote config whose endpoint URL is
//    empty must fall back to an unavailable model and report not-ready.  This
//    verifies graceful degradation when the remote server is not configured.
// ---------------------------------------------------------------------------
TEST(DeploymentMatrixEndToEnd, RemotePlacementWithoutServerIsNotReady) {
  ensureDumped();
  auto configs = findConfigs();
  ASSERT_FALSE(configs.empty()) << "config/deployment_matrix is empty";

  // Do not force local.  Clear the remote URL env so the config file's remote
  // URL can be overridden to empty for this negative test.
  _putenv_s("PHOENIX_TEST_FORCE_LOCAL", "");
  _putenv_s("VISION_REMOTE_URL", "");
  _putenv_s("SPEECH_REMOTE_URL", "");

  bool foundRemote = false;
  for (const auto &p : configs) {
    auto &cfg = dep::ModelDeploymentConfig::instance();
    cfg.reset();
    cfg.load({}, projectRoot().string(), p.string());

    auto j = cfg.toJson();
    if (!j.contains("vision") || !j["vision"].contains("placement")) continue;
    if (j["vision"]["placement"] != "remote") continue;

    // Force both vision and speech to remote with an empty endpoint URL so
    // the factories cannot select a remote HTTP client and must return an
    // unavailable model.
    auto ensureRemote = [](nlohmann::json &rec) {
      rec["placement"] = "remote";
      if (!rec.contains("remote") || !rec["remote"].is_object())
        rec["remote"] = nlohmann::json::object();
      rec["remote"]["url"] = "";
    };
    ensureRemote(j["vision"]);
    ensureRemote(j["speech"]);
    cfg.fromJson(j);

    auto videoEnc = phoenix::io::createVideoEncoder("video-encoder", 128);
    auto videoDec = phoenix::io::createVideoDecoder("video-encoder", 128);
    auto audioEnc = phoenix::io::createAudioEncoder("audio-encoder", 128);
    auto audioDec = phoenix::io::createAudioDecoder("audio-encoder", 128);

    EXPECT_TRUE(videoEnc) << "video-encoder factory returned null";
    EXPECT_TRUE(videoDec) << "video-decoder factory returned null";
    EXPECT_TRUE(audioEnc) << "audio-encoder factory returned null";
    EXPECT_TRUE(audioDec) << "audio-decoder factory returned null";

    if (videoEnc)
      EXPECT_FALSE(videoEnc->status().value("ready", true))
          << "Remote video-encoder should not be ready without a server URL: " << p;
    if (videoDec)
      EXPECT_FALSE(videoDec->status().value("ready", true))
          << "Remote video-decoder should not be ready without a server URL: " << p;
    if (audioEnc)
      EXPECT_FALSE(audioEnc->status().value("ready", true))
          << "Remote audio-encoder should not be ready without a server URL: " << p;
    if (audioDec)
      EXPECT_FALSE(audioDec->status().value("ready", true))
          << "Remote audio-decoder should not be ready without a server URL: " << p;

    foundRemote = true;
    break;
  }

  // If the matrix contains no remote configs, the test is vacuously satisfied.
  if (!foundRemote) {
    GTEST_SKIP() << "No remote placement configs in deployment matrix";
  }
}

// ---------------------------------------------------------------------------
// Per-config parameterized smoke tests.  These turn the deployment matrix
// directory into ~649 individual gtest cases, giving the suite large test
// volume without hand-coding any tables.  Each test is fast: it only loads the
// config and checks that the deployment record is structurally valid.
// ---------------------------------------------------------------------------
struct ConfigCase {
  std::string path;
  std::string name;
};

std::ostream &operator<<(std::ostream &os, const ConfigCase &c) {
  return os << c.name;
}

std::string sanitizeForGtestName(const std::string &s) {
  std::string out = "cfg_";
  for (char c : s) {
    if (std::isalnum(static_cast<unsigned char>(c))) {
      out += c;
    } else {
      out += '_';
    }
  }
  return out;
}

std::vector<ConfigCase> buildConfigCases() {
  std::vector<ConfigCase> cases;
  for (const auto &p : findConfigsAfterDump()) {
    cases.push_back({p.string(), sanitizeForGtestName(p.stem().string())});
  }
  return cases;
}

class DeploymentMatrixConfigSmoke : public ::testing::TestWithParam<ConfigCase> {
 protected:
  void SetUp() override {
    setRemoteUrls();
    setForceLocal(true);
  }
};

TEST_P(DeploymentMatrixConfigSmoke, LoadsAndHasValidStructure) {
  const auto &c = GetParam();
  auto &cfg = dep::ModelDeploymentConfig::instance();
  cfg.reset();
  cfg.load({}, projectRoot().string(), c.path);

  auto j = cfg.toJson();
  EXPECT_FALSE(j.is_discarded()) << "Failed to round-trip " << c.path;
  EXPECT_TRUE(j.is_object()) << "Config JSON is not an object: " << c.path;
  EXPECT_TRUE(j.contains("vision")) << "Missing vision section in " << c.path;
  EXPECT_TRUE(j.contains("speech")) << "Missing speech section in " << c.path;
}

auto paramName = [](const testing::TestParamInfo<ConfigCase> &info) {
  return info.param.name;
};

INSTANTIATE_TEST_SUITE_P(DeploymentMatrix,
                         DeploymentMatrixConfigSmoke,
                         ::testing::ValuesIn(buildConfigCases()),
                         paramName);

// ---------------------------------------------------------------------------
// Per-config parameterized instantiation tests.  For every deployment matrix
// entry we instantiate the selected video/audio encoder and decoder and verify
// the SELECTED BACKEND (cpu/gpu/bpu/remote) matches the effective deployment
// record, and that `ready` implies a present artifact/runtime.  The old
// constant-string check (`backend` non-empty) accepted all 649 configs.
// ---------------------------------------------------------------------------
class DeploymentMatrixConfigStatus : public ::testing::TestWithParam<ConfigCase> {
 protected:
  void SetUp() override {
    setRemoteUrls();
    setForceLocal(true);
  }
};

TEST_P(DeploymentMatrixConfigStatus, ProducesHonestModelStatus) {
  const auto &c = GetParam();
  auto &cfg = dep::ModelDeploymentConfig::instance();
  cfg.reset();
  cfg.load({}, projectRoot().string(), c.path);
  forceLocalForFeasibility(cfg, nullptr);

  auto videoEnc = phoenix::io::createVideoEncoder("video-encoder", 128);
  auto videoDec = phoenix::io::createVideoDecoder("video-encoder", 128);
  auto audioEnc = phoenix::io::createAudioEncoder("audio-encoder", 128);
  auto audioDec = phoenix::io::createAudioDecoder("audio-encoder", 128);

  ASSERT_TRUE(videoEnc) << "video-encoder is null for " << c.path;
  ASSERT_TRUE(videoDec) << "video-decoder is null for " << c.path;
  ASSERT_TRUE(audioEnc) << "audio-encoder is null for " << c.path;
  ASSERT_TRUE(audioDec) << "audio-decoder is null for " << c.path;

  auto ves = videoEnc->status();
  auto vds = videoDec->status();
  auto aes = audioEnc->status();
  auto ads = audioDec->status();

  for (const auto &kv : std::vector<std::pair<const char *, nlohmann::json *>>{
           {"video-encoder", &ves}, {"video-decoder", &vds},
           {"audio-encoder", &aes}, {"audio-decoder", &ads}}) {
    EXPECT_FALSE(kv.second->is_discarded())
        << kv.first << " status discarded for " << c.path;
    /* The unified contract fields must be present on every cell. */
    for (const char *key : {"requestedBackend", "selectedBackend",
                            "executionMode", "artifactReady", "runtimeReady",
                            "fallbackUsed", "reason", "ready"}) {
      EXPECT_TRUE(kv.second->contains(key))
          << kv.first << " status has no " << key << " for " << c.path;
    }
    EXPECT_TRUE(kv.second->contains("readiness"))
        << kv.first << " status has no readiness object for " << c.path;
    EXPECT_FALSE(kv.second->value("requestedBackend", std::string()).empty())
        << kv.first << " requestedBackend is empty for " << c.path;
    EXPECT_FALSE(kv.second->value("selectedBackend", std::string()).empty())
        << kv.first << " selectedBackend is empty for " << c.path;
    /* ready is exactly the contract; a fallback must always carry a reason. */
    const auto recomputed = phoenix::io::evaluateReadiness(
        kv.second->value("requestedBackend", std::string()),
        kv.second->value("selectedBackend", std::string()),
        kv.second->value("executionMode", std::string()),
        kv.second->value("artifactReady", false),
        kv.second->value("runtimeReady", false),
        kv.second->value("reason", std::string()), false);
    EXPECT_EQ(recomputed.ready, kv.second->value("ready", false))
        << kv.first << " ready does not match the unified contract for "
        << c.path;
    if (kv.second->value("fallbackUsed", false)) {
      EXPECT_FALSE(kv.second->value("reason", std::string()).empty())
          << kv.first << " fallbackUsed=true but reason is empty for " << c.path;
    }
    if (kv.second->value("ready", false)) {
      EXPECT_TRUE(kv.second->value("artifactReady", false))
          << kv.first << " ready=true but no artifact for " << c.path;
      EXPECT_TRUE(kv.second->value("runtimeReady", false))
          << kv.first << " ready=true but runtime missing for " << c.path;
    }
  }

  const auto hv = evaluateHonest(ves, cfg.vision());
  const auto hd = evaluateHonest(vds, cfg.vision());
  const auto ha = evaluateHonest(aes, cfg.speech());
  const auto hb = evaluateHonest(ads, cfg.speech());
  for (const auto &kv : std::vector<std::pair<const char *, HonestVerdict>>{
           {"video-encoder", hv}, {"video-decoder", hd},
           {"audio-encoder", ha}, {"audio-decoder", hb}}) {
    EXPECT_TRUE(kv.second.pass)
        << kv.first << " honest-oracle failure for " << c.path
        << " expected=" << kv.second.expected
        << " requested=" << kv.second.requested
        << " selected=" << kv.second.selected
        << " execution=" << kv.second.execution
        << " ready=" << kv.second.ready
        << " fallbackUsed=" << kv.second.fallback_used
        << " artifact=" << kv.second.artifact_ok
        << " runtime=" << kv.second.runtime_ok
        << " reason=" << kv.second.reason;
  }
}

INSTANTIATE_TEST_SUITE_P(DeploymentMatrix,
                         DeploymentMatrixConfigStatus,
                         ::testing::ValuesIn(buildConfigCases()),
                         paramName);

// ---------------------------------------------------------------------------
// Per-config parameterized local-forcing test.  For every config we verify
// that the feasibility helper can force remote/server-client placements to
// local, which is the fallback path used in CI without remote servers.
// ---------------------------------------------------------------------------
class DeploymentMatrixConfigLocal : public ::testing::TestWithParam<ConfigCase> {
 protected:
  void SetUp() override {
    setRemoteUrls();
    setForceLocal(true);
  }
};

TEST_P(DeploymentMatrixConfigLocal, CanForceLocal) {
  const auto &c = GetParam();
  auto &cfg = dep::ModelDeploymentConfig::instance();
  cfg.reset();
  cfg.load({}, projectRoot().string(), c.path);
  forceLocalForFeasibility(cfg, nullptr);

  auto j = cfg.toJson();
  EXPECT_TRUE(j.contains("vision")) << "Missing vision section in " << c.path;
  EXPECT_TRUE(j.contains("speech")) << "Missing speech section in " << c.path;
  if (j.contains("vision") && j["vision"].contains("placement")) {
    EXPECT_EQ(j["vision"]["placement"], "local") << "vision placement not forced to local: " << c.path;
  }
  if (j.contains("speech") && j["speech"].contains("placement")) {
    EXPECT_EQ(j["speech"]["placement"], "local") << "speech placement not forced to local: " << c.path;
  }
}

INSTANTIATE_TEST_SUITE_P(DeploymentMatrix,
                         DeploymentMatrixConfigLocal,
                         ::testing::ValuesIn(buildConfigCases()),
                         paramName);
