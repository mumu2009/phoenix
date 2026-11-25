/* Golden tests for the v10.2 audio ONNX readiness probe (2026-11-25).
 *
 * The bug these pin: AudioLocalOnnxModel::status() used to report
 * `ready = modelReady && onnxRuntimeAvailable()` where the latter ran
 * `python -c "import onnxruntime"` and required *printed output*.  The import
 * is silent, so the shipped additive_jepa/speech_encoder+decoder best.onnx pair
 * was always reported not-ready (108 deployment-matrix configs) even though it
 * runs on CPU.  The probe now loads both sessions and runs one deterministic
 * encode+decode, bounded at 5 s and cached once per process.
 *
 * Contracts pinned here:
 *   1. ready => the encoder and decoder really ran, every output was finite,
 *      and the product decode path returns a non-degenerate waveform;
 *   2. a missing artifact is never ready (and never spawns a probe);
 *   3. a corrupt artifact is artifactReady but not runtimeReady;
 *   4. the cached wrapper reuses one probe per process and stays bounded.
 */

#include <gtest/gtest.h>

#include "audio_model.hpp"
#include "local_onnx.hpp"
#include "model_deployment.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

namespace {

fs::path projectRoot() {
  // .../phoenix/tests/gtest/unit/io/test_audio_onnx_probe.cpp
  return fs::path(__FILE__)
      .parent_path()
      .parent_path()
      .parent_path()
      .parent_path()
      .parent_path();
}

fs::path audioEncoderPath() {
  return projectRoot() / "runtime_store" / "models" / "additive_jepa" /
         "speech_encoder" / "best.onnx";
}

fs::path audioDecoderPath() {
  return projectRoot() / "runtime_store" / "models" / "additive_jepa" /
         "speech_decoder" / "best.onnx";
}

bool allFinite(const std::vector<float> &v) {
  for (float x : v) {
    if (!std::isfinite(x)) return false;
  }
  return true;
}

bool hasVariation(const std::vector<uint8_t> &v) {
  if (v.empty()) return false;
  const auto mm = std::minmax_element(v.begin(), v.end());
  return *mm.second != *mm.first;
}

std::vector<uint8_t> sinePcm(int sampleRate, int seconds = 1) {
  const int total = sampleRate * seconds;
  std::vector<uint8_t> out(static_cast<size_t>(total) * 2);
  for (int i = 0; i < total; ++i) {
    const double t = static_cast<double>(i) / static_cast<double>(sampleRate);
    const auto s = static_cast<int16_t>(0.5 * 32767.0 *
                                        std::sin(2.0 * 3.14159265358979323846 *
                                                 440.0 * t));
    out[static_cast<size_t>(2 * i)] = static_cast<uint8_t>(s & 0xff);
    out[static_cast<size_t>(2 * i) + 1] =
        static_cast<uint8_t>((static_cast<uint16_t>(s) >> 8) & 0xff);
  }
  return out;
}

int probeTimeoutMs() { return 5000; }

}  // namespace

TEST(AudioOnnxProbe, ShippedPairIsReadyAndDecodesFinite) {
  const auto enc = audioEncoderPath();
  const auto dec = audioDecoderPath();
  if (!fs::is_regular_file(enc) || !fs::is_regular_file(dec)) {
    GTEST_SKIP() << "shipped audio ONNX pair is not present: " << enc << " / "
                 << dec;
  }

  const auto probe = phoenix::io::probeAudioOnnxPipeline(enc.string(),
                                                         dec.string(),
                                                         probeTimeoutMs());
  EXPECT_TRUE(probe.artifactReady) << probe.detail;
  EXPECT_TRUE(probe.runtimeReady) << probe.detail;
  EXPECT_TRUE(probe.encoderFinite) << probe.detail;
  EXPECT_TRUE(probe.decoderFinite) << probe.detail;
  EXPECT_GE(probe.distinctConcepts, 2) << probe.detail;
  EXPECT_LT(probe.elapsedMs, probeTimeoutMs()) << probe.detail;

  auto &cfg = phoenix::deployment::ModelDeploymentConfig::instance();
  cfg.reset();
  auto encoder = phoenix::io::createAudioEncoder("audio-encoder", 128);
  auto decoder = phoenix::io::createAudioDecoder("audio-encoder", 128);
  ASSERT_TRUE(encoder);
  ASSERT_TRUE(decoder);

  const auto encoderStatus = encoder->status();
  const auto decoderStatus = decoder->status();
  ASSERT_TRUE(encoderStatus.value("ready", false)) << encoderStatus.dump();
  ASSERT_TRUE(decoderStatus.value("ready", false)) << decoderStatus.dump();
  ASSERT_TRUE(encoderStatus.value("artifactReady", false));
  ASSERT_TRUE(encoderStatus.value("runtimeReady", false));
  ASSERT_TRUE(decoderStatus.value("artifactReady", false));
  ASSERT_TRUE(decoderStatus.value("runtimeReady", false));

  const auto conceptVector = encoder->encode(sinePcm(16000), 16000, "audio/pcm");
  ASSERT_EQ(conceptVector.size(), 128u);
  ASSERT_TRUE(allFinite(conceptVector));
  const auto waveform = decoder->decode(conceptVector, "audio/pcm", 16000);
  ASSERT_EQ(waveform.size(), 16000u);
  EXPECT_TRUE(hasVariation(waveform));
}

TEST(AudioOnnxProbe, MissingArtifactIsNotReady) {
  const auto enc = audioEncoderPath();
  const auto dec = audioDecoderPath();
  const auto missing = projectRoot() / "runtime_store" / "models" /
                       "additive_jepa" / "speech_encoder" /
                       "definitely-not-shipped.onnx";

  const auto missingEncoder =
      phoenix::io::probeAudioOnnxPipeline(missing.string(), dec.string(),
                                          probeTimeoutMs());
  EXPECT_FALSE(missingEncoder.artifactReady);
  EXPECT_FALSE(missingEncoder.runtimeReady);
  EXPECT_FALSE(missingEncoder.encoderFinite);

  const auto missingDecoder =
      phoenix::io::probeAudioOnnxPipeline(enc.string(), missing.string(),
                                          probeTimeoutMs());
  EXPECT_FALSE(missingDecoder.artifactReady);
  EXPECT_FALSE(missingDecoder.runtimeReady);
  EXPECT_FALSE(missingDecoder.decoderFinite);
}

TEST(AudioOnnxProbe, CorruptArtifactIsNotRuntimeReady) {
  const auto bad = fs::temp_directory_path() /
                   "phoenix-audio-probe-corrupt-20261125.onnx";
  {
    std::ofstream out(bad, std::ios::binary | std::ios::trunc);
    out << "this is not an onnx model";
  }
  const auto probe = phoenix::io::probeAudioOnnxPipeline(
      bad.string(), bad.string(), probeTimeoutMs());
  EXPECT_TRUE(probe.artifactReady);
  EXPECT_FALSE(probe.runtimeReady);
  EXPECT_FALSE(probe.encoderFinite);
  std::error_code ec;
  fs::remove(bad, ec);
}

TEST(AudioOnnxProbe, CachedProbeReusesOneProbePerProcess) {
  const auto enc = audioEncoderPath();
  const auto dec = audioDecoderPath();
  if (!fs::is_regular_file(enc) || !fs::is_regular_file(dec)) {
    GTEST_SKIP() << "shipped audio ONNX pair is not present";
  }

  const auto t0 = std::chrono::steady_clock::now();
  const auto first =
      phoenix::io::cachedAudioOnnxPipelineProbe(enc.string(), dec.string(),
                                                probeTimeoutMs());
  const auto t1 = std::chrono::steady_clock::now();
  const auto second =
      phoenix::io::cachedAudioOnnxPipelineProbe(enc.string(), dec.string(),
                                                probeTimeoutMs());
  const auto t2 = std::chrono::steady_clock::now();

  EXPECT_TRUE(first.runtimeReady);
  EXPECT_TRUE(second.runtimeReady);
  EXPECT_TRUE(second.cached);
  const auto firstMs =
      std::chrono::duration_cast<std::chrono::milliseconds>(t1 - t0).count();
  const auto secondMs =
      std::chrono::duration_cast<std::chrono::milliseconds>(t2 - t1).count();
  if (!first.cached) {
    EXPECT_LT(firstMs, probeTimeoutMs())
        << "uncached probe must respect its 5 s deadline";
  }
  EXPECT_LT(secondMs, 100) << "cached probe must not respawn python";
}
