/* Golden tests for the v10.1 unified readiness contract (2026-11-26).
 *
 * The bug these pin: the video/audio factories constructed the CPU ONNX model
 * for a declared bpu/gpu cell without recording the request, so status()
 * reported selected=cpu and ready=true with no fallback flag and no reason.
 * The deployment matrix therefore counted 216 "false-ready" configs whose
 * declared accelerator had silently disappeared.
 *
 * Contract pinned here:
 *   ready = artifactReady && runtimeReady &&
 *           (selected == requested || fallbackAllowed)
 * where fallbackAllowed = !io.readiness.requireDeclaredBackend.
 *
 * Golden cases:
 *   1. requested bpu -> selected cpu, fallbackUsed=true, reason names bpu,
 *      ready=true under the default policy;
 *   2. the same cell under strict mode -> ready=false, reason starts with
 *      "fallback:";
 *   3. gpu provider absent -> selected cpu fallback with a provider reason;
 *   4. gpu provider present + enough free VRAM -> selected=gpu (selection is
 *      driven by the probe; the override avoids needing real hardware);
 *   5. provider present but not enough free VRAM -> cpu fallback, no forced
 *      oversubscription (TDR guard);
 *   6. the shared formula is identical for every requested/selected pair;
 *   7. audio uses the same contract (declared gpu -> cpu onnx-runner).
 */

#include <gtest/gtest.h>

#include "audio_model.hpp"
#include "local_onnx.hpp"
#include "model_deployment.hpp"
#include "video_model.hpp"

#include <chrono>
#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <string>
#include <vector>

namespace dep = phoenix::deployment;
namespace fs = std::filesystem;

namespace {

class EnvGuard {
 public:
  EnvGuard(const char *name, const char *value) : name_(name) {
    const char *old = std::getenv(name);
    hadOld_ = old != nullptr;
    if (old) old_ = old;
    _putenv_s(name_.c_str(), value ? value : "");
  }
  ~EnvGuard() {
    _putenv_s(name_.c_str(), hadOld_ ? old_.c_str() : "");
  }
  EnvGuard(const EnvGuard &) = delete;
  EnvGuard &operator=(const EnvGuard &) = delete;

 private:
  std::string name_;
  std::string old_;
  bool hadOld_ = false;
};

fs::path projectRoot() {
  // .../phoenix/tests/gtest/unit/io/test_io_readiness_contract.cpp
  return fs::path(__FILE__)
      .parent_path()
      .parent_path()
      .parent_path()
      .parent_path()
      .parent_path();
}

void configureVision(dep::LocalBackendType backend) {
  auto &cfg = dep::ModelDeploymentConfig::instance();
  cfg.reset();
  nlohmann::json j;
  j["vision"] = {{"placement", "local"},
                 {"localBackend", dep::localBackendTypeToString(backend)}};
  j["speech"] = {{"placement", "local"}, {"localBackend", "cpu"}};
  cfg.fromJson(j);
}

void configureSpeech(dep::LocalBackendType backend) {
  auto &cfg = dep::ModelDeploymentConfig::instance();
  cfg.reset();
  nlohmann::json j;
  j["vision"] = {{"placement", "local"}, {"localBackend", "cpu"}};
  j["speech"] = {{"placement", "local"},
                 {"localBackend", dep::localBackendTypeToString(backend)}};
  cfg.fromJson(j);
}

bool hasPrefix(const std::string &s, const std::string &prefix) {
  return s.rfind(prefix, 0) == 0;
}

bool contains(const std::string &s, const std::string &needle) {
  return s.find(needle) != std::string::npos;
}

}  // namespace

TEST(IoReadinessContract, DeclaredBpuFallsBackToCpuAndIsHonestReadyByDefault) {
  EnvGuard strict("IO_READINESS_REQUIRE_DECLARED_BACKEND", "");
  configureVision(dep::LocalBackendType::Bpu);

  auto encoder = phoenix::io::createVideoEncoder("video-encoder", 128);
  ASSERT_TRUE(encoder);
  const auto s = encoder->status();

  if (s.value("selectedBackend", std::string()) == "bpu") {
    GTEST_SKIP() << "host exposes the BPU runtime; the fallback case is N/A";
  }
  ASSERT_TRUE(s.value("artifactReady", false))
      << "shipped vision encoder artifact missing: " << s.value("modelPath", std::string());

  EXPECT_EQ(s.value("requestedBackend", std::string()), "bpu");
  EXPECT_EQ(s.value("selectedBackend", std::string()), "cpu");
  EXPECT_EQ(s.value("executionMode", std::string()), "onnx-runner");
  EXPECT_TRUE(s.value("fallbackUsed", false));
  EXPECT_FALSE(s.value("reason", std::string()).empty());
  EXPECT_TRUE(contains(s.value("reason", std::string()), "bpu"));
  EXPECT_TRUE(s.value("runtimeReady", false));
  EXPECT_TRUE(s.value("ready", false))
      << "default policy must accept the explicitly-reported CPU fallback";
  EXPECT_FALSE(s.value("requireDeclaredBackend", true));

  ASSERT_TRUE(s.contains("readiness") && s["readiness"].is_object());
  EXPECT_EQ(s["readiness"].value("requested", std::string()), "bpu");
  EXPECT_EQ(s["readiness"].value("selected", std::string()), "cpu");
  EXPECT_TRUE(s["readiness"].value("fallbackUsed", false));
  EXPECT_TRUE(s["readiness"].value("ready", false));
}

TEST(IoReadinessContract, StrictModeFlagsBpuFallbackAsNotReady) {
  EnvGuard strict("IO_READINESS_REQUIRE_DECLARED_BACKEND", "1");
  configureVision(dep::LocalBackendType::Bpu);

  auto encoder = phoenix::io::createVideoEncoder("video-encoder", 128);
  ASSERT_TRUE(encoder);
  const auto s = encoder->status();
  if (s.value("selectedBackend", std::string()) == "bpu") {
    GTEST_SKIP() << "host exposes the BPU runtime; the fallback case is N/A";
  }

  EXPECT_EQ(s.value("requestedBackend", std::string()), "bpu");
  EXPECT_EQ(s.value("selectedBackend", std::string()), "cpu");
  EXPECT_TRUE(s.value("fallbackUsed", false));
  EXPECT_TRUE(s.value("requireDeclaredBackend", false));
  EXPECT_FALSE(s.value("ready", true))
      << "strict mode must not call a declared-bpu CPU fallback ready";
  EXPECT_TRUE(hasPrefix(s.value("reason", std::string()), "fallback:"))
      << "strict reason must be explicit: " << s.value("reason", std::string());
}

TEST(IoReadinessContract, GpuProviderAbsentFallsBackToCpuWithReason) {
  EnvGuard strict("IO_READINESS_REQUIRE_DECLARED_BACKEND", "");
  EnvGuard provider("PHOENIX_ONNX_GPU_PROVIDER_OVERRIDE", "none");
  EnvGuard vram("PHOENIX_ONNX_GPU_FREE_VRAM_MIB", "8192");
  configureVision(dep::LocalBackendType::Gpu);

  auto encoder = phoenix::io::createVideoEncoder("video-encoder", 128);
  ASSERT_TRUE(encoder);
  const auto s = encoder->status();
  if (s.value("selectedBackend", std::string()) == "gpu") {
    GTEST_SKIP() << "host selected a real GPU despite the override";
  }

  EXPECT_EQ(s.value("requestedBackend", std::string()), "gpu");
  EXPECT_EQ(s.value("selectedBackend", std::string()), "cpu");
  EXPECT_TRUE(s.value("fallbackUsed", false));
  EXPECT_FALSE(s.value("gpuProviderAvailable", true));
  EXPECT_TRUE(contains(s.value("reason", std::string()), "gpu-provider"));
  EXPECT_TRUE(s.value("ready", false))
      << "provider-absent CPU fallback is honest-ready by default";
}

TEST(IoReadinessContract, GpuProviderPresentAndVramSufficientSelectsGpu) {
  EnvGuard strict("IO_READINESS_REQUIRE_DECLARED_BACKEND", "");
  EnvGuard provider("PHOENIX_ONNX_GPU_PROVIDER_OVERRIDE",
                    "CUDAExecutionProvider");
  EnvGuard vram("PHOENIX_ONNX_GPU_FREE_VRAM_MIB", "8192");
  EnvGuard headroom("IO_READINESS_GPU_VRAM_HEADROOM_MIB", "1024");
  EnvGuard enabled("IO_READINESS_GPU_ENABLED", "1");
  configureVision(dep::LocalBackendType::Gpu);

  auto encoder = phoenix::io::createVideoEncoder("video-encoder", 128);
  ASSERT_TRUE(encoder);
  const auto s = encoder->status();
  if (!s.value("artifactReady", false)) {
    GTEST_SKIP() << "shipped vision encoder artifact missing";
  }

  /* Selection only: this pins the probe/decision branch without running a
     kernel.  The real activation gate is the isolated 10-image GPU run
     described in doc/v10.1/deployment_ready_completion.md; on this host no
     GPU provider exists, so that run is reported as skipped. */
  EXPECT_EQ(s.value("requestedBackend", std::string()), "gpu");
  EXPECT_EQ(s.value("selectedBackend", std::string()), "gpu");
  EXPECT_EQ(s.value("executionMode", std::string()), "onnx-runner");
  EXPECT_FALSE(s.value("fallbackUsed", true));
  EXPECT_TRUE(s.value("gpuProviderAvailable", false));
  EXPECT_EQ(s.value("gpuProvider", std::string()), "CUDAExecutionProvider");
  EXPECT_TRUE(s.value("gpuDecision", std::string()).empty());
  EXPECT_TRUE(s.value("ready", false));
}

TEST(IoReadinessContract, GpuProviderPresentButVramShortFallsBackNotOversubscribed) {
  EnvGuard strict("IO_READINESS_REQUIRE_DECLARED_BACKEND", "");
  EnvGuard provider("PHOENIX_ONNX_GPU_PROVIDER_OVERRIDE",
                    "CUDAExecutionProvider");
  EnvGuard vram("PHOENIX_ONNX_GPU_FREE_VRAM_MIB", "64");
  EnvGuard headroom("IO_READINESS_GPU_VRAM_HEADROOM_MIB", "1024");
  EnvGuard enabled("IO_READINESS_GPU_ENABLED", "1");
  configureVision(dep::LocalBackendType::Gpu);

  auto encoder = phoenix::io::createVideoEncoder("video-encoder", 128);
  ASSERT_TRUE(encoder);
  const auto s = encoder->status();

  EXPECT_EQ(s.value("requestedBackend", std::string()), "gpu");
  EXPECT_EQ(s.value("selectedBackend", std::string()), "cpu");
  EXPECT_TRUE(s.value("fallbackUsed", false));
  EXPECT_TRUE(contains(s.value("reason", std::string()), "insufficient"));
  EXPECT_LT(s.value("gpuFreeVramMiB", 0LL),
            s.value("gpuNeededMiB", 0LL) + s.value("gpuHeadroomMiB", 0LL));
}

/* TDR gate: the GPU path is only activated when it passes this small isolated
   run.  On a host with no GPU provider it skips with the probe reason instead
   of pretending the path was verified.  If a real provider is present this
   runs 10 images through the selected GPU encoder in isolation. */
TEST(IoReadinessContract, VisionGpuTenImageIsolationRun) {
  EnvGuard strict("IO_READINESS_REQUIRE_DECLARED_BACKEND", "");
  EnvGuard headroom("IO_READINESS_GPU_VRAM_HEADROOM_MIB", "1024");
  configureVision(dep::LocalBackendType::Gpu);

  auto encoder = phoenix::io::createVideoEncoder("video-encoder", 128);
  ASSERT_TRUE(encoder);
  auto s = encoder->status();
  if (s.value("selectedBackend", std::string()) != "gpu") {
    GTEST_SKIP() << "isolated GPU run not attempted: "
                 << s.value("reason", std::string())
                 << " | provider=" << s.value("gpuProvider", std::string())
                 << " freeVramMiB=" << s.value("gpuFreeVramMiB", -1LL)
                 << " neededMiB=" << s.value("gpuNeededMiB", 0LL)
                 << " headroomMiB=" << s.value("gpuHeadroomMiB", 0LL);
  }

  const auto t0 = std::chrono::steady_clock::now();
  for (int i = 0; i < 10; ++i) {
    std::vector<uint8_t> image(224 * 224 * 3);
    for (int y = 0; y < 224; ++y) {
      for (int x = 0; x < 224; ++x) {
        const size_t base = static_cast<size_t>((y * 224 + x) * 3);
        image[base + 0] = static_cast<uint8_t>((x + i * 7) % 256);
        image[base + 1] = static_cast<uint8_t>((y + i * 11) % 256);
        image[base + 2] = static_cast<uint8_t>((x + y + i * 13) % 256);
      }
    }
    const auto embedding = encoder->encode(image, 224, 224, "image/png");
    ASSERT_EQ(embedding.size(), 128u)
        << "GPU isolated image " << i << " failed: "
        << encoder->status().value("error", std::string());
    for (float v : embedding) {
      EXPECT_TRUE(std::isfinite(v));
    }
  }
  const auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
                           std::chrono::steady_clock::now() - t0)
                           .count();
  // A wedged GPU path (TDR) would blow this bound; 10 CPU/GPU images are < 30 s.
  EXPECT_LT(elapsed, 30000) << "10-image isolated GPU run exceeded 30 s";
}

TEST(IoReadinessContract, SharedFormulaIsUnifiedAcrossBackends) {
  const auto bpuFallback = phoenix::io::evaluateReadiness(
      "bpu", "cpu", "onnx-runner", true, true,
      "declared bpu unavailable: no hbDNN", 0);
  EXPECT_TRUE(bpuFallback.fallbackUsed);
  EXPECT_TRUE(bpuFallback.fallbackAllowed);
  EXPECT_TRUE(bpuFallback.ready);

  const auto bpuStrict = phoenix::io::evaluateReadiness(
      "bpu", "cpu", "onnx-runner", true, true,
      "declared bpu unavailable: no hbDNN", 1);
  EXPECT_FALSE(bpuStrict.ready);
  EXPECT_TRUE(hasPrefix(bpuStrict.reason, "fallback:"));

  const auto cpu = phoenix::io::evaluateReadiness(
      "cpu", "cpu", "onnx-runner", true, true, "", 0);
  EXPECT_FALSE(cpu.fallbackUsed);
  EXPECT_TRUE(cpu.ready);

  const auto autoPick = phoenix::io::evaluateReadiness(
      "auto", "cpu", "onnx-runner", true, true, "", 0);
  EXPECT_FALSE(autoPick.fallbackUsed);
  EXPECT_TRUE(autoPick.ready);

  const auto gpuPick = phoenix::io::evaluateReadiness(
      "gpu", "gpu", "onnx-runner", true, true, "", 0);
  EXPECT_FALSE(gpuPick.fallbackUsed);
  EXPECT_TRUE(gpuPick.ready);

  const auto noArtifact = phoenix::io::evaluateReadiness(
      "gpu", "cpu", "onnx-runner", false, true,
      "declared gpu unavailable: no provider", 0);
  EXPECT_TRUE(noArtifact.fallbackUsed);
  EXPECT_FALSE(noArtifact.ready);
  EXPECT_TRUE(contains(noArtifact.reason, "artifact-missing"));

  const auto unavailable = phoenix::io::evaluateReadiness(
      "remote", "unavailable", "unavailable", false, false,
      "remote-endpoint-url-missing", 0);
  EXPECT_FALSE(unavailable.fallbackUsed);
  EXPECT_FALSE(unavailable.ready);
  EXPECT_TRUE(contains(unavailable.reason, "remote-endpoint-url-missing"));

  /* runtimeReady=false always wins over the fallback allowance. */
  const auto runtimeDown = phoenix::io::evaluateReadiness(
      "bpu", "cpu", "onnx-runner", true, false, "declared bpu unavailable", 0);
  EXPECT_FALSE(runtimeDown.ready);
}

TEST(IoReadinessContract, AudioUsesTheSameContractForDeclaredGpu) {
  EnvGuard strict("IO_READINESS_REQUIRE_DECLARED_BACKEND", "");
  EnvGuard provider("PHOENIX_ONNX_GPU_PROVIDER_OVERRIDE", "none");
  EnvGuard vram("PHOENIX_ONNX_GPU_FREE_VRAM_MIB", "8192");
  configureSpeech(dep::LocalBackendType::Gpu);

  auto encoder = phoenix::io::createAudioEncoder("audio-encoder", 128);
  ASSERT_TRUE(encoder);
  const auto s = encoder->status();
  if (!s.value("artifactReady", false) || !s.value("runtimeReady", false)) {
    GTEST_SKIP() << "shipped audio ONNX pair/probe unavailable";
  }

  EXPECT_EQ(s.value("requestedBackend", std::string()), "gpu");
  EXPECT_EQ(s.value("selectedBackend", std::string()), "cpu");
  EXPECT_EQ(s.value("executionMode", std::string()), "onnx-runner");
  EXPECT_TRUE(s.value("fallbackUsed", false));
  EXPECT_FALSE(s.value("reason", std::string()).empty());
  EXPECT_TRUE(s.value("ready", false));
}
