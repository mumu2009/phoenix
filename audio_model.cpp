/* audio_model.cpp - Factory and HBDNN/fallback for 1D audio world model interface
 */

#include "audio_model.hpp"
#include "local_onnx.hpp"
#include "model_deployment.hpp"
#include "phoenix_config.hpp"
#include "rdk_x5_bpu.hpp"
#include "semantic_unit.hpp"
#include "subprocess.hpp"

#include <cstdio>

#ifndef PHOENIX_EDGE_SPEECH_ENABLED
#define PHOENIX_EDGE_SPEECH_ENABLED 1
#endif

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <numeric>
#include <random>
#include <sstream>
#include <string>

namespace phoenix {
namespace io {

namespace {

constexpr int kFixedInputSamples = 16000;
constexpr int kEncoderOutputDim = 128;
constexpr int kDecoderOutputSamples = 15872;

std::string speechIjepaDir(const std::string &variantId) {
  if (variantId == "audio-encoder" || variantId == "speech_encoder") return "speech_encoder";
  if (variantId == "audio-16k") return "speech_16k";
  if (variantId == "audio-22k") return "speech_22k";
  if (variantId == "audio-44k") return "speech_44k";
  if (variantId == "audio-48k") return "speech_48k";
  return variantId;
}

std::string additiveDirFor(const std::string &ijepaDir, const std::string &modelKind) {
  std::string dir = ijepaDir;
  const bool isEncoder = (modelKind == "encoder");
  auto pos = dir.find("_decoder");
  if (isEncoder && pos != std::string::npos) {
    dir.replace(pos, 8, "_encoder");
    return dir;
  }
  pos = dir.find("_encoder");
  if (!isEncoder && pos != std::string::npos) {
    dir.replace(pos, 8, "_decoder");
  }
  return dir;
}

std::string resolveBpuModelPath(const std::string &envOverride,
                                const std::string &modelKind,
                                const std::string &ijepaDir) {
  if (!envOverride.empty()) return envOverride;

  const std::vector<std::string> names = [modelKind]() {
    if (modelKind == "encoder") return std::vector<std::string>{"best.bin", "model_encoder.bin", "encoder.bin", "model.bin", "ijepa.bin"};
    if (modelKind == "decoder") return std::vector<std::string>{"best.bin", "model_decoder.bin", "decoder.bin", "decode.bin"};
    return std::vector<std::string>{"best.bin", "model.bin"};
  }();

  const std::vector<std::string> roots = {
      std::string("runtime_store/models/additive_jepa/") + additiveDirFor(ijepaDir, modelKind),
      std::string("runtime_store/models/ijepa/") + ijepaDir,
  };

  std::error_code ec;
  for (const auto &root : roots) {
    for (const auto &name : names) {
      std::filesystem::path p = std::filesystem::path(root) / name;
      if (std::filesystem::is_regular_file(p, ec)) return p.string();
    }
  }
  return {};
}

std::string resolveOnnxModelPath(const std::string &modelKind,
                                 const std::string &ijepaDir) {
  const std::vector<std::string> names = {"best.onnx", "model.onnx"};
  const std::vector<std::string> roots = {
      std::string("runtime_store/models/additive_jepa/") + additiveDirFor(ijepaDir, modelKind),
      std::string("runtime_store/models/ijepa/") + ijepaDir,
  };

  std::error_code ec;
  for (const auto &root : roots) {
    for (const auto &name : names) {
      std::filesystem::path p = std::filesystem::path(root) / name;
      if (std::filesystem::is_regular_file(p, ec)) return p.string();
    }
  }
  return {};
}

nlohmann::json readModelManifest(const std::filesystem::path &modelDir) {
  std::filesystem::path manifestPath = modelDir / "model.manifest.json";
  std::ifstream in(manifestPath, std::ios::binary);
  if (!in) return {};
  try {
    nlohmann::json j;
    in >> j;
    return j;
  } catch (const std::exception &) {
    return {};
  }
}

static std::filesystem::path temporaryInputPath() {
  static std::atomic<uint64_t> sequence{0};
  return std::filesystem::temp_directory_path() /
         ("phoenix-audio-" + std::to_string(sequence.fetch_add(1)) + ".tensor");
}

/**
 * @brief Local HBDNN-backed 1D audio world model.
 *
 * Uses the RDK X5 hbDNN runtime for both the whole-clip audio encoder
 * (1x1x1x16000 -> 1x128) and the waveform decoder (1x128x1x1 -> 1x1x1x15872).
 */
class AudioHbdnnModel : public AudioModel {
 public:
  AudioHbdnnModel(AudioModelConfig cfg, int targetDim,
                  std::string requested = "bpu")
      : cfg_(std::move(cfg)),
        targetDim_(targetDim > 0 ? targetDim : 128),
        requested_(std::move(requested)),
        modelPath_(resolveBpuModelPath(phoenix::resolveConfig<std::string>("jepa.speech.horizonModel", "", "JEPA_SPEECH_HORIZON_MODEL"), "encoder", speechIjepaDir(cfg_.id))),
        decoderPath_(resolveBpuModelPath(phoenix::resolveConfig<std::string>("jepa.speech.horizonDecoderModel", "", "JEPA_SPEECH_HORIZON_DECODER_MODEL"), "decoder", speechIjepaDir(cfg_.id))),
        predictorWeights_(static_cast<size_t>(targetDim_ * targetDim_), 0.0f),
        predictorBias_(static_cast<size_t>(targetDim_), 0.0f),
        textAlignment_(static_cast<size_t>(targetDim_), 0.0f) {
    for (int i = 0; i < targetDim_; ++i) {
      predictorWeights_[static_cast<size_t>(i * targetDim_ + i)] = 1.0f;
    }
  }

  std::vector<float> encode(const std::vector<uint8_t> &audioBytes,
                            int sampleRate,
                            const std::string &mimeType) override {
    auto samples = preprocessAudio(audioBytes, sampleRate, mimeType);
    auto input = prepareInput(samples, {});
    auto out = runEncoderBpu(input);
    if (!out.empty()) ++samples_;
    return out;
  }

  std::vector<float> encodeContext(const std::vector<uint8_t> &audioBytes,
                                   int sampleRate,
                                   const std::string &mimeType,
                                   const std::vector<bool> &mask) override {
    auto samples = preprocessAudio(audioBytes, sampleRate, mimeType);
    auto input = prepareInput(samples, mask);
    auto out = runEncoderBpu(input);
    if (!out.empty()) ++samples_;
    return out;
  }

  std::vector<float> encodeTarget(const std::vector<uint8_t> &audioBytes,
                                  int sampleRate,
                                  const std::string &mimeType,
                                  const std::vector<int> &windowIndices) override {
    auto samples = preprocessAudio(audioBytes, sampleRate, mimeType);
    const int windows = countWindows(static_cast<int>(samples.size()));
    std::vector<bool> mask;
    if (!windowIndices.empty()) {
      mask.assign(static_cast<size_t>(windows), false);
      for (int idx : windowIndices) {
        if (idx >= 0 && idx < windows) mask[static_cast<size_t>(idx)] = true;
      }
    }
    auto input = prepareInput(samples, mask);
    auto out = runEncoderBpu(input);
    if (!out.empty()) ++samples_;
    return out;
  }

  std::vector<float> predictTarget(const std::vector<float> &contextRepr,
                                   const std::vector<int> & /*targetPos*/) override {
    if (contextRepr.size() != static_cast<size_t>(targetDim_)) {
      lastError_ = "predictor input dimension mismatch";
      return {};
    }
    std::vector<float> out(static_cast<size_t>(targetDim_), 0.0f);
    for (int i = 0; i < targetDim_; ++i) {
      float v = predictorBias_[static_cast<size_t>(i)];
      for (int j = 0; j < targetDim_; ++j) {
        v += predictorWeights_[static_cast<size_t>(i * targetDim_ + j)] * contextRepr[static_cast<size_t>(j)];
      }
      out[static_cast<size_t>(i)] = v;
    }
    return out;
  }

  float adapt(const std::vector<uint8_t> &audioBytes,
              int sampleRate,
              const std::string &mimeType,
              int steps,
              float lr) override {
    if (steps < 1 || lr < 0.0f) {
      lastError_ = "invalid adaptation parameters";
      return -1.0f;
    }
    if (targetDim_ <= 0) {
      lastError_ = "target dimension not set";
      return -1.0f;
    }

    auto samples = preprocessAudio(audioBytes, sampleRate, mimeType);
    const int totalWindows = countWindows(static_cast<int>(samples.size()));
    if (totalWindows < 2) {
      lastError_ = "not enough windows for predictor adaptation";
      return -1.0f;
    }

    std::mt19937 rng(static_cast<unsigned>(adaptSteps_ + 0x1DEA));
    float totalLoss = 0.0f;
    for (int step = 0; step < steps; ++step) {
      std::vector<int> order(totalWindows);
      std::iota(order.begin(), order.end(), 0);
      std::shuffle(order.begin(), order.end(), rng);

      const int targetCount = std::max(1, totalWindows / 3);
      std::vector<int> targetIndices(order.begin(), order.begin() + targetCount);

      std::vector<bool> contextMask(static_cast<size_t>(totalWindows), true);
      for (int t : targetIndices) contextMask[static_cast<size_t>(t)] = false;

      auto context = encodeContext(audioBytes, sampleRate, mimeType, contextMask);
      auto target = encodeTarget(audioBytes, sampleRate, mimeType, targetIndices);
      if (context.size() != static_cast<size_t>(targetDim_) ||
          target.size() != static_cast<size_t>(targetDim_)) {
        lastError_ = "context/target dimension mismatch";
        return -1.0f;
      }

      auto pred = predictTarget(context, targetIndices);
      if (pred.size() != target.size()) {
        lastError_ = "predictor output dimension mismatch";
        return -1.0f;
      }

      double loss = 0.0;
      std::vector<float> error(pred.size());
      for (size_t i = 0; i < pred.size(); ++i) {
        error[i] = pred[i] - target[i];
        loss += static_cast<double>(error[i]) * static_cast<double>(error[i]);
      }
      loss /= static_cast<double>(pred.size());
      totalLoss += static_cast<float>(loss);

      for (int i = 0; i < targetDim_; ++i) {
        for (int j = 0; j < targetDim_; ++j) {
          predictorWeights_[static_cast<size_t>(i * targetDim_ + j)] -=
              lr * error[static_cast<size_t>(i)] * context[static_cast<size_t>(j)];
        }
        predictorBias_[static_cast<size_t>(i)] -= lr * error[static_cast<size_t>(i)];
      }
      ++adaptSteps_;
      ++samples_;
    }

    lastError_.clear();
    return totalLoss / static_cast<float>(steps);
  }

  float contrastiveAdapt(const std::vector<uint8_t> &audioBytes,
                         int sampleRate,
                         const std::string &mimeType,
                         const std::vector<float> &textConcept,
                         float /*temperature*/) override {
    if (audioBytes.empty() || textConcept.empty()) {
      lastError_ = "contrastive adaptation requires audio and text concept";
      return -1.0f;
    }
    auto speechConcept = encode(audioBytes, sampleRate, mimeType);
    if (speechConcept.empty()) {
      lastError_ = "audio encoding failed";
      return -1.0f;
    }

    auto textInSpeechSpace = phoenix::multimodal::projectToDimension(textConcept, static_cast<size_t>(targetDim_), 0x53505458U);
    if (textInSpeechSpace.size() != speechConcept.size()) {
      lastError_ = "contrastive adaptation dimension mismatch";
      return -1.0f;
    }

    const float n = static_cast<float>(contrastiveSamples_);
    for (size_t i = 0; i < textAlignment_.size(); ++i) {
      const float diff = textInSpeechSpace[i] - speechConcept[i];
      textAlignment_[i] = (textAlignment_[i] * n + diff) / (n + 1.0f);
    }
    ++contrastiveSamples_;

    double dot = 0.0;
    double a2 = 0.0;
    double b2 = 0.0;
    for (size_t i = 0; i < speechConcept.size(); ++i) {
      dot += static_cast<double>(speechConcept[i]) * static_cast<double>(textInSpeechSpace[i]);
      a2 += static_cast<double>(speechConcept[i]) * static_cast<double>(speechConcept[i]);
      b2 += static_cast<double>(textInSpeechSpace[i]) * static_cast<double>(textInSpeechSpace[i]);
    }
    const double denom = std::sqrt(a2 * b2);
    return denom > 1e-8 ? static_cast<float>(1.0 - dot / denom) : 1.0f;
  }

  std::vector<uint8_t> decode(const std::vector<float> &conceptVector,
                              const std::string &mimeType,
                              size_t lengthHint) override {
    if (decoderPath_.empty()) {
      lastError_ = "audio horizon decoder model is required for decode";
      return {};
    }
    if (!rdk_x5_bpu::available()) {
      lastError_ = "RDK X5 hbDNN runtime is unavailable";
      return {};
    }
    if (static_cast<int>(conceptVector.size()) != targetDim_) {
      lastError_ = "decode concept dimension does not match targetDim";
      return {};
    }

    std::vector<float> decoderConcept = conceptVector;
    if (static_cast<int>(decoderConcept.size()) != kEncoderOutputDim) {
      decoderConcept = phoenix::multimodal::projectToDimension(decoderConcept, static_cast<size_t>(kEncoderOutputDim), 0x1DEA);
    }

    const std::filesystem::path inputPath = temporaryInputPath();
    {
      std::ofstream output(inputPath, std::ios::binary | std::ios::trunc);
      output.write(reinterpret_cast<const char *>(decoderConcept.data()),
                   static_cast<std::streamsize>(decoderConcept.size() * sizeof(float)));
      if (!output) {
        lastError_ = "unable to write decoder concept tensor";
        return {};
      }
    }

    const auto result = rdk_x5_bpu::execute(nlohmann::json{{"bpuModelPath", decoderPath_},
                                                              {"bpuInputFloatsPath", inputPath.string()},
                                                              {"maxBpuOutputValues", kDecoderOutputSamples}});
    std::error_code ec;
    std::filesystem::remove(inputPath, ec);
    if (!result.value("executed", false)) {
      lastError_ = result.value("error", std::string("hbDNN decoder inference failed"));
      return {};
    }
    const auto outputs = result.value("outputs", nlohmann::json::array());
    if (!outputs.is_array() || outputs.empty() || !outputs[0].contains("values") || !outputs[0]["values"].is_array()) {
      lastError_ = "audio horizon decoder must expose a float waveform output";
      return {};
    }
    const auto values = outputs[0]["values"].get<std::vector<float>>();

    const size_t targetLen = lengthHint > 0 ? lengthHint : static_cast<size_t>(cfg_.sampleRate);
    std::vector<float> waveform(targetLen, 0.0f);
    const size_t toCopy = std::min(values.size(), targetLen);
    std::copy(values.begin(), values.begin() + toCopy, waveform.begin());

    std::vector<uint8_t> raw(targetLen);
    for (size_t i = 0; i < targetLen; ++i) {
      float norm = (waveform[i] + 1.0f) * 127.5f;
      raw[i] = static_cast<uint8_t>(std::max(0.0f, std::min(255.0f, norm)));
    }

    if (mimeType == "audio/wav") {
      auto header = buildWavHeader(static_cast<uint32_t>(targetLen), static_cast<uint32_t>(cfg_.sampleRate));
      std::vector<uint8_t> out;
      out.reserve(header.size() + raw.size());
      out.insert(out.end(), header.begin(), header.end());
      out.insert(out.end(), raw.begin(), raw.end());
      ++samples_;
      lastError_.clear();
      return out;
    }

    ++samples_;
    lastError_.clear();
    return raw;
  }

  nlohmann::json status() const override {
    std::error_code ec;
    bool modelReady = !modelPath_.empty() && std::filesystem::is_regular_file(modelPath_, ec);
    bool decoderReady = !decoderPath_.empty() && std::filesystem::is_regular_file(decoderPath_, ec);
    bool bpuReady = rdk_x5_bpu::available();
    std::string backend = kind_.empty() ? std::string("horizon-hbdnn") : kind_;
    if (!bpuReady || !modelReady) backend += "-unavailable";
    const bool artifactReady = kind_ == "audio-decoder" ? decoderReady : modelReady;
    const ReadinessContract readiness = evaluateReadiness(
        requested_, "bpu", "hbdnn", artifactReady, bpuReady,
        bpuReady ? std::string()
                 : std::string("bpu-runtime-unavailable: RDK X5 hbDNN "
                               "runtime/compiled .bin not present"));
    nlohmann::json j = {{"id", cfg_.id}, {"arch", cfg_.arch},
                        {"backend", backend},
                        {"sampleRate", cfg_.sampleRate},
                        {"windowSamples", cfg_.windowSamples},
                        {"strideSamples", cfg_.strideSamples},
                        {"targetDim", targetDim_},
                        {"samples", samples_},
                        {"modelPath", modelPath_},
                        {"decoderPath", decoderPath_},
                        {"decoderReady", decoderReady && bpuReady},
                        {"error", lastError_}};
    applyReadinessContract(j, readiness);
    return j;
  }

  const AudioModelConfig &config() const override { return cfg_; }

 private:
  std::vector<float> preprocessAudio(const std::vector<uint8_t> &payload,
                                     int sampleRate,
                                     const std::string &mimeType) const {
    size_t offset = 0;
    if (mimeType == "audio/wav" && payload.size() >= 4) {
      if (payload[0] == 'R' && payload[1] == 'I' && payload[2] == 'F' && payload[3] == 'F') {
        offset = 44;
      }
    }
    if (offset > payload.size()) offset = payload.size();

    std::vector<float> samples(payload.size() - offset);
    for (size_t i = 0; i < samples.size(); ++i) {
      samples[i] = (static_cast<float>(payload[offset + i]) / 127.5f) - 1.0f;
    }

    if (sampleRate > 0 && sampleRate != cfg_.sampleRate && !samples.empty()) {
      const float ratio = static_cast<float>(cfg_.sampleRate) / static_cast<float>(sampleRate);
      const size_t outLen = static_cast<size_t>(static_cast<float>(samples.size()) * ratio + 0.5f);
      if (outLen > 0) {
        std::vector<float> resampled(outLen);
        for (size_t i = 0; i < outLen; ++i) {
          const float src = static_cast<float>(i) / ratio;
          const size_t lo = static_cast<size_t>(std::floor(src));
          const size_t hi = std::min(lo + 1, samples.size() - 1);
          const float frac = src - static_cast<float>(lo);
          resampled[i] = samples[lo] * (1.0f - frac) + samples[hi] * frac;
        }
        samples = std::move(resampled);
      }
    }
    return samples;
  }

  int countWindows(int sampleCount) const {
    if (sampleCount < cfg_.windowSamples) return 0;
    return 1 + (sampleCount - cfg_.windowSamples) / cfg_.strideSamples;
  }

  std::vector<float> prepareInput(const std::vector<float> &samples,
                                  const std::vector<bool> &mask) const {
    std::vector<float> masked = samples;
    const int windows = countWindows(static_cast<int>(masked.size()));
    if (!mask.empty()) {
      for (int w = 0; w < windows; ++w) {
        if (w < static_cast<int>(mask.size()) && mask[static_cast<size_t>(w)]) continue;
        const int start = w * cfg_.strideSamples;
        for (int k = 0; k < cfg_.windowSamples; ++k) {
          const size_t idx = static_cast<size_t>(start + k);
          if (idx < masked.size()) masked[idx] = 0.0f;
        }
      }
    }

    std::vector<float> input(static_cast<size_t>(kFixedInputSamples), 0.0f);
    const size_t toCopy = std::min(masked.size(), static_cast<size_t>(kFixedInputSamples));
    std::copy(masked.begin(), masked.begin() + toCopy, input.begin());
    return input;
  }

  std::vector<float> runEncoderBpu(const std::vector<float> &input) {
    if (modelPath_.empty()) {
      lastError_ = "audio horizon encoder model is required";
      return {};
    }
    if (!rdk_x5_bpu::available()) {
      lastError_ = "RDK X5 hbDNN runtime is unavailable";
      return {};
    }
    if (static_cast<int>(input.size()) != kFixedInputSamples) {
      lastError_ = "BPU audio input must contain 16000 samples";
      return {};
    }

    const std::filesystem::path inputPath = temporaryInputPath();
    {
      std::ofstream output(inputPath, std::ios::binary | std::ios::trunc);
      output.write(reinterpret_cast<const char *>(input.data()),
                   static_cast<std::streamsize>(input.size() * sizeof(float)));
      if (!output) {
        lastError_ = "unable to write BPU audio input tensor";
        return {};
      }
    }

    const auto result = rdk_x5_bpu::execute(nlohmann::json{{"bpuModelPath", modelPath_},
                                                              {"bpuInputFloatsPath", inputPath.string()},
                                                              {"maxBpuOutputValues", kEncoderOutputDim}});
    std::error_code ec;
    std::filesystem::remove(inputPath, ec);
    if (!result.value("executed", false)) {
      lastError_ = result.value("error", std::string("hbDNN inference failed"));
      return {};
    }

    const auto outputs = result.value("outputs", nlohmann::json::array());
    if (!outputs.is_array() || outputs.empty() || !outputs[0].contains("values") || !outputs[0]["values"].is_array()) {
      lastError_ = "audio horizon model must expose a float embedding output";
      return {};
    }

    auto values = outputs[0]["values"].get<std::vector<float>>();
    if (static_cast<int>(values.size()) != kEncoderOutputDim) {
      lastError_ = "audio embedding output dimension is not 128";
      return {};
    }

    if (targetDim_ != kEncoderOutputDim) {
      values = phoenix::multimodal::projectToDimension(values, static_cast<size_t>(targetDim_), 0x1DEA);
    }
    if (textAlignment_.size() == values.size()) {
      for (size_t i = 0; i < values.size(); ++i) values[i] += textAlignment_[i];
    }
    return phoenix::multimodal::normalizeVector(values);
  }

  static std::vector<uint8_t> buildWavHeader(uint32_t dataSize, uint32_t sampleRate,
                                             uint16_t numChannels = 1, uint16_t bitsPerSample = 8) {
    std::vector<uint8_t> header(44, 0);
    const uint16_t audioFormat = 1;  // PCM
    const uint32_t byteRate = sampleRate * numChannels * bitsPerSample / 8;
    const uint16_t blockAlign = numChannels * bitsPerSample / 8;

    auto write4 = [&](size_t off, uint32_t v) {
      header[off] = static_cast<uint8_t>(v & 0xff);
      header[off + 1] = static_cast<uint8_t>((v >> 8) & 0xff);
      header[off + 2] = static_cast<uint8_t>((v >> 16) & 0xff);
      header[off + 3] = static_cast<uint8_t>((v >> 24) & 0xff);
    };
    auto write2 = [&](size_t off, uint16_t v) {
      header[off] = static_cast<uint8_t>(v & 0xff);
      header[off + 1] = static_cast<uint8_t>((v >> 8) & 0xff);
    };

    header[0] = 'R'; header[1] = 'I'; header[2] = 'F'; header[3] = 'F';
    write4(4, 36 + dataSize);
    header[8] = 'W'; header[9] = 'A'; header[10] = 'V'; header[11] = 'E';
    header[12] = 'f'; header[13] = 'm'; header[14] = 't'; header[15] = ' ';
    write4(16, 16);
    write2(20, audioFormat);
    write2(22, numChannels);
    write4(24, sampleRate);
    write4(28, byteRate);
    write2(32, blockAlign);
    write2(34, bitsPerSample);
    header[36] = 'd'; header[37] = 'a'; header[38] = 't'; header[39] = 'a';
    write4(40, dataSize);
    return header;
  }

  AudioModelConfig cfg_;
  int targetDim_;
  std::string requested_ = "bpu";
  std::string modelPath_;
  std::string decoderPath_;
  std::vector<float> predictorWeights_;
  std::vector<float> predictorBias_;
  std::vector<float> textAlignment_;
  size_t samples_ = 0;
  size_t contrastiveSamples_ = 0;
  size_t adaptSteps_ = 0;
  std::string lastError_;
};

/* Deterministic fallback that implements the 1D audio world model interface.
   It is not the real model; it is here so the semantic contract can be
   exercised before a compiled backend is wired in. */
class AudioFallbackModel : public AudioModel {
 public:
  AudioFallbackModel(AudioModelConfig cfg, int targetDim,
                     std::string requested = "cpu")
      : cfg_(std::move(cfg)),
        targetDim_(targetDim > 0 ? targetDim : 128),
        requested_(std::move(requested)),
        textAlignment_(static_cast<size_t>(targetDim_), 0.0f),
        predictorWeights_(static_cast<size_t>(targetDim_ * targetDim_), 0.0f),
        predictorBias_(static_cast<size_t>(targetDim_), 0.0f) {
    for (int i = 0; i < targetDim_; ++i) {
      predictorWeights_[static_cast<size_t>(i * targetDim_ + i)] = 1.0f;
    }
  }

  std::vector<float> encode(const std::vector<uint8_t> &audioBytes,
                            int sampleRate,
                            const std::string &mimeType) override {
    auto samples = preprocess(audioBytes, sampleRate, mimeType);
    auto out = windowStatsToConcept(samples, {});
    if (!out.empty()) ++samples_;
    lastError_.clear();
    return out;
  }

  std::vector<float> encodeContext(const std::vector<uint8_t> &audioBytes,
                                   int sampleRate,
                                   const std::string &mimeType,
                                   const std::vector<bool> &mask) override {
    auto samples = preprocess(audioBytes, sampleRate, mimeType);
    auto out = windowStatsToConcept(samples, mask);
    if (!out.empty()) ++samples_;
    return out;
  }

  std::vector<float> encodeTarget(const std::vector<uint8_t> &audioBytes,
                                  int sampleRate,
                                  const std::string &mimeType,
                                  const std::vector<int> &windowIndices) override {
    auto samples = preprocess(audioBytes, sampleRate, mimeType);
    const int windows = static_cast<int>(countWindows(static_cast<int>(samples.size())));
    std::vector<bool> mask;
    if (!windowIndices.empty()) {
      mask.assign(windows, false);
      for (int idx : windowIndices) {
        if (idx >= 0 && idx < windows) mask[idx] = true;
      }
    }
    auto out = windowStatsToConcept(samples, mask);
    if (!out.empty()) ++samples_;
    return out;
  }

  std::vector<float> predictTarget(const std::vector<float> &contextRepr,
                                   const std::vector<int> & /*targetPos*/) override {
    if (contextRepr.size() != static_cast<size_t>(targetDim_)) {
      lastError_ = "predictor input dimension mismatch";
      return {};
    }
    std::vector<float> out(static_cast<size_t>(targetDim_), 0.0f);
    for (int i = 0; i < targetDim_; ++i) {
      float v = predictorBias_[static_cast<size_t>(i)];
      for (int j = 0; j < targetDim_; ++j) {
        v += predictorWeights_[static_cast<size_t>(i * targetDim_ + j)] * contextRepr[static_cast<size_t>(j)];
      }
      out[static_cast<size_t>(i)] = v;
    }
    return out;
  }

  float adapt(const std::vector<uint8_t> &audioBytes,
              int sampleRate,
              const std::string &mimeType,
              int steps,
              float lr) override {
    if (audioBytes.empty()) {
      lastError_ = "audio bytes are empty";
      return -1.0f;
    }
    if (steps < 1) steps = 1;
    if (lr < 0.0f) lr = 0.0f;

    auto samples = preprocess(audioBytes, sampleRate, mimeType);
    const int totalWindows = countWindows(static_cast<int>(samples.size()));
    if (totalWindows < 2) {
      // For tiny inputs (e.g. unit-test beeps) there aren't enough windows to
      // run masked-window self-supervision.  The fallback just returns zero
      // loss and lets the downstream contrastive step still produce a concept.
      ++samples_;
      lastError_.clear();
      return 0.0f;
    }

    float totalLoss = 0.0f;
    std::mt19937 rng(0x1DEA);
    for (int step = 0; step < steps; ++step) {
      std::vector<int> windowOrder(totalWindows);
      std::iota(windowOrder.begin(), windowOrder.end(), 0);
      std::shuffle(windowOrder.begin(), windowOrder.end(), rng);

      const int targetCount = std::max(1, totalWindows / 3);
      std::vector<int> targetIndices(windowOrder.begin(), windowOrder.begin() + targetCount);
      std::vector<bool> contextMask(static_cast<size_t>(totalWindows), true);
      for (int t : targetIndices) contextMask[static_cast<size_t>(t)] = false;

      auto context = encodeContext(audioBytes, sampleRate, mimeType, contextMask);
      auto target = encodeTarget(audioBytes, sampleRate, mimeType, targetIndices);
      if (context.size() != static_cast<size_t>(targetDim_) ||
          target.size() != static_cast<size_t>(targetDim_)) {
        lastError_ = "context/target dimension mismatch";
        return -1.0f;
      }

      auto pred = predictTarget(context, targetIndices);
      if (pred.size() != target.size()) {
        lastError_ = "predictor output dimension mismatch";
        return -1.0f;
      }

      double loss = 0.0;
      std::vector<float> error(pred.size());
      for (size_t i = 0; i < pred.size(); ++i) {
        error[i] = pred[i] - target[i];
        loss += static_cast<double>(error[i]) * static_cast<double>(error[i]);
      }
      loss /= static_cast<double>(pred.size());
      totalLoss += static_cast<float>(loss);

      const float stepSize = lr;
      for (int i = 0; i < targetDim_; ++i) {
        for (int j = 0; j < targetDim_; ++j) {
          predictorWeights_[static_cast<size_t>(i * targetDim_ + j)] -=
              stepSize * error[static_cast<size_t>(i)] * context[static_cast<size_t>(j)];
        }
        predictorBias_[static_cast<size_t>(i)] -= stepSize * error[static_cast<size_t>(i)];
      }
    }

    ++samples_;
    lastError_.clear();
    return totalLoss / static_cast<float>(steps);
  }

  float contrastiveAdapt(const std::vector<uint8_t> &audioBytes,
                         int sampleRate,
                         const std::string &mimeType,
                         const std::vector<float> &textConcept,
                         float /*temperature*/) override {
    if (audioBytes.empty() || textConcept.empty()) return -1.0f;
    auto speechConcept = encode(audioBytes, sampleRate, mimeType);
    if (speechConcept.empty()) return -1.0f;

    auto textInSpeechSpace = phoenix::multimodal::projectToDimension(textConcept, static_cast<size_t>(targetDim_), 0x53505458U);
    if (textInSpeechSpace.size() != speechConcept.size()) return -1.0f;

    const float n = static_cast<float>(contrastiveSamples_);
    for (size_t i = 0; i < textAlignment_.size(); ++i) {
      const float diff = textInSpeechSpace[i] - speechConcept[i];
      textAlignment_[i] = (textAlignment_[i] * n + diff) / (n + 1.0f);
    }
    ++contrastiveSamples_;

    double dot = 0.0;
    double a2 = 0.0;
    double b2 = 0.0;
    for (size_t i = 0; i < speechConcept.size(); ++i) {
      dot += static_cast<double>(speechConcept[i]) * static_cast<double>(textInSpeechSpace[i]);
      a2 += static_cast<double>(speechConcept[i]) * static_cast<double>(speechConcept[i]);
      b2 += static_cast<double>(textInSpeechSpace[i]) * static_cast<double>(textInSpeechSpace[i]);
    }
    const double denom = std::sqrt(a2 * b2);
    return denom > 1e-8 ? static_cast<float>(1.0 - dot / denom) : 1.0f;
  }

  std::vector<uint8_t> decode(const std::vector<float> &conceptVector,
                              const std::string & /*mimeType*/,
                              size_t lengthHint) override {
    const size_t len = lengthHint > 0 ? lengthHint : static_cast<size_t>(cfg_.sampleRate);
    std::vector<float> waveform(len, 0.0f);
    for (size_t t = 0; t < len; ++t) {
      float v = 0.0f;
      for (size_t i = 0; i < conceptVector.size(); ++i) {
        constexpr float kPi = 3.14159265358979323846f;
        const float freq = static_cast<float>(i + 1) * 2.0f * kPi / static_cast<float>(len);
        v += conceptVector[i] * std::sin(freq * static_cast<float>(t));
      }
      waveform[t] = v;
    }
    float lo = *std::min_element(waveform.begin(), waveform.end());
    float hi = *std::max_element(waveform.begin(), waveform.end());
    float range = hi - lo;
    std::vector<uint8_t> raw(len);
    for (size_t i = 0; i < len; ++i) {
      float norm = (range > 1e-8f) ? (waveform[i] - lo) / range : 0.5f;
      raw[i] = static_cast<uint8_t>(std::max(0.0f, std::min(255.0f, norm * 255.0f)));
    }
    return raw;
  }

  nlohmann::json status() const override {
    const ReadinessContract readiness = evaluateReadiness(
        requested_, "cpu", "fallback", /*artifactReady=*/false,
        /*runtimeReady=*/true,
        "deterministic-cpu-fallback: no compiled audio artifact");
    nlohmann::json j;
    j["id"] = cfg_.id;
    j["arch"] = cfg_.arch;
    j["backend"] = kind_.empty() ? std::string("fallback") : kind_;
    j["sampleRate"] = cfg_.sampleRate;
    j["windowSamples"] = cfg_.windowSamples;
    j["strideSamples"] = cfg_.strideSamples;
    j["targetDim"] = targetDim_;
    j["samples"] = samples_;
    j["contrastiveSamples"] = contrastiveSamples_;
    j["error"] = lastError_;
    j["note"] = "deterministic CPU fallback for environments without BPU runtime";
    applyReadinessContract(j, readiness);
    return j;
  }

  const AudioModelConfig &config() const override { return cfg_; }

 private:
  AudioModelConfig cfg_;
  int targetDim_;
  std::string requested_ = "cpu";
  size_t samples_ = 0;
  size_t contrastiveSamples_ = 0;
  std::vector<float> textAlignment_;
  std::vector<float> predictorWeights_;
  std::vector<float> predictorBias_;
  std::string lastError_;

  int countWindows(int sampleCount) const {
    if (sampleCount < cfg_.windowSamples) return 0;
    return 1 + (sampleCount - cfg_.windowSamples) / cfg_.strideSamples;
  }

  std::vector<float> preprocess(const std::vector<uint8_t> &payload,
                                int sampleRate,
                                const std::string & /*mimeType*/) const {
    std::vector<float> samples(payload.size());
    for (size_t i = 0; i < payload.size(); ++i) {
      samples[i] = (static_cast<float>(payload[i]) / 127.5f) - 1.0f;
    }
    if (sampleRate > 0 && sampleRate != cfg_.sampleRate && !samples.empty()) {
      const float ratio = static_cast<float>(cfg_.sampleRate) / static_cast<float>(sampleRate);
      const size_t outLen = static_cast<size_t>(static_cast<float>(samples.size()) * ratio + 0.5f);
      if (outLen > 0) {
        std::vector<float> resampled(outLen);
        for (size_t i = 0; i < outLen; ++i) {
          const float src = static_cast<float>(i) / ratio;
          const size_t lo = static_cast<size_t>(std::floor(src));
          const size_t hi = std::min(lo + 1, samples.size() - 1);
          const float frac = src - static_cast<float>(lo);
          resampled[i] = samples[lo] * (1.0f - frac) + samples[hi] * frac;
        }
        samples = std::move(resampled);
      }
    }
    return samples;
  }

  std::vector<float> windowStatsToConcept(const std::vector<float> &samples,
                                          const std::vector<bool> &mask) const {
    using namespace phoenix::multimodal;
    const int windows = countWindows(static_cast<int>(samples.size()));
    std::vector<float> stats;
    stats.reserve(2 * std::max(0, windows));
    for (int w = 0; w < windows; ++w) {
      if (!mask.empty() && !mask[w]) continue;
      float mean = 0.0f;
      float sq = 0.0f;
      int count = 0;
      const int start = w * cfg_.strideSamples;
      for (int k = 0; k < cfg_.windowSamples; ++k) {
        const size_t idx = static_cast<size_t>(start + k);
        if (idx >= samples.size()) continue;
        float v = samples[idx];
        mean += v;
        sq += v * v;
        ++count;
      }
      if (count == 0) continue;
      mean /= static_cast<float>(count);
      float var = (sq / static_cast<float>(count)) - (mean * mean);
      stats.push_back(mean);
      stats.push_back(std::sqrt(std::max(0.0f, var)));
    }
    if (stats.empty()) {
      stats.assign(2, 0.0f);
    }
    auto projected = projectToDimension(stats, static_cast<size_t>(targetDim_), 0x1DEA);
    if (textAlignment_.size() == projected.size()) {
      for (size_t i = 0; i < projected.size(); ++i) projected[i] += textAlignment_[i];
    }
    return normalizeVector(projected);
  }
};



/**
 * @brief Remote implementation of the 1-D audio world model.
 *
 * Forwards encode/decode requests to a remote HTTP/JSON endpoint.  The encode
 * call expects a float embedding of size @c targetDim_; the decode call expects
 * a base64-encoded payload in return.  Local adaptation and contrastive
 * learning are not supported by a remote inference-only model.
 */
class AudioRemoteModel : public AudioModel {
 public:
  AudioRemoteModel(AudioModelConfig cfg, int targetDim,
                          const phoenix::deployment::RemoteEndpoint &endpoint)
      : cfg_(std::move(cfg)), targetDim_(targetDim > 0 ? targetDim : 128),
        endpoint_(endpoint) {}

  std::vector<float> encode(const std::vector<uint8_t> &audioBytes,
                            int sampleRate,
                            const std::string &mimeType) override {
    nlohmann::json payload;
    payload["modality"] = "audio";
    payload["mimeType"] = mimeType;
    payload["sampleRate"] = sampleRate;
    payload["payloadBase64"] = phoenix::deployment::RemoteModelClient::base64Encode(audioBytes);
    payload["conceptDim"] = targetDim_;

    auto result = phoenix::deployment::RemoteModelClient::call(endpoint_, payload);
    if (!result.value("ok", false)) {
      lastError_ = result.value("error", std::string("remote audio encode failed"));
      return {};
    }
    auto embedding = parseFloatVectorFromJson(result.value("embedding", nlohmann::json::array()));
    if (static_cast<int>(embedding.size()) != targetDim_) {
      lastError_ = "remote audio embedding dimension mismatch";
      return {};
    }
    ++samples_;
    lastError_.clear();
    return embedding;
  }

  std::vector<float> encodeContext(const std::vector<uint8_t> &audioBytes,
                                   int sampleRate,
                                   const std::string &mimeType,
                                   const std::vector<bool> &) override {
    return encode(audioBytes, sampleRate, mimeType);
  }

  std::vector<float> encodeTarget(const std::vector<uint8_t> &audioBytes,
                                  int sampleRate,
                                  const std::string &mimeType,
                                  const std::vector<int> &) override {
    // Remote endpoints are inference-only; return the full utterance embedding.
    return encode(audioBytes, sampleRate, mimeType);
  }

  std::vector<float> predictTarget(const std::vector<float> &contextRepr,
                                   const std::vector<int> &) override {
    // No remote predictor exposed; identity is the safest deterministic default.
    return std::vector<float>(contextRepr.begin(), contextRepr.end());
  }

  float adapt(const std::vector<uint8_t> &, int, const std::string &, int, float) override {
    lastError_ = "remote runtime adaptation is not supported";
    return -1.0f;
  }

  float contrastiveAdapt(const std::vector<uint8_t> &audioBytes,
                         int sampleRate,
                         const std::string &mimeType,
                         const std::vector<float> &textConcept,
                         float /*temperature*/) override {
    if (audioBytes.empty() || textConcept.empty()) {
      lastError_ = "remote contrastive adaptation requires audio and text concept";
      return -1.0f;
    }
    auto speechConcept = encode(audioBytes, sampleRate, mimeType);
    if (speechConcept.empty()) return -1.0f;

    auto textInSpeechSpace = phoenix::multimodal::projectToDimension(textConcept, static_cast<size_t>(targetDim_), 0x53505458U);
    if (textInSpeechSpace.size() != speechConcept.size()) {
      lastError_ = "remote contrastive adaptation dimension mismatch";
      return -1.0f;
    }

    double dot = 0.0;
    double a2 = 0.0;
    double b2 = 0.0;
    for (size_t i = 0; i < speechConcept.size(); ++i) {
      dot += static_cast<double>(speechConcept[i]) * static_cast<double>(textInSpeechSpace[i]);
      a2 += static_cast<double>(speechConcept[i]) * static_cast<double>(speechConcept[i]);
      b2 += static_cast<double>(textInSpeechSpace[i]) * static_cast<double>(textInSpeechSpace[i]);
    }
    const double denom = std::sqrt(a2 * b2);
    if (denom < 1e-8) {
      lastError_ = "remote contrastive adaptation received a zero vector";
      return -1.0f;
    }
    lastError_.clear();
    return static_cast<float>(1.0 - dot / denom);
  }

  std::vector<uint8_t> decode(const std::vector<float> &conceptVector,
                              const std::string &mimeType,
                              size_t lengthHint) override {
    nlohmann::json payload;
    payload["modality"] = "audio";
    payload["decode"] = true;
    payload["mimeType"] = mimeType;
    payload["lengthHint"] = lengthHint;
    payload["conceptVector"] = conceptVector;

    auto result = phoenix::deployment::RemoteModelClient::call(endpoint_, payload);
    if (!result.value("ok", false)) {
      lastError_ = result.value("error", std::string("remote audio decode failed"));
      return {};
    }
    auto encoded = result.value("payloadBase64", std::string());
    if (encoded.empty()) {
      lastError_ = "remote audio decode returned empty payload";
      return {};
    }
    auto decoded = phoenix::deployment::RemoteModelClient::base64Decode(encoded);
    if (decoded.empty() && !encoded.empty()) {
      lastError_ = "remote audio decode returned invalid base64";
      return {};
    }
    return decoded;
  }

  nlohmann::json status() const override {
    const bool configured = !endpoint_.url.empty();
    const ReadinessContract readiness = evaluateReadiness(
        "remote", "remote", "http-json", configured, configured,
        configured ? std::string()
                   : std::string("remote-endpoint-url-missing"));
    nlohmann::json j = {{"id", cfg_.id}, {"arch", cfg_.arch},
                        {"backend", kind_.empty() ? std::string("remote") : kind_},
                        {"url", endpoint_.url}, {"method", endpoint_.method},
                        {"targetDim", targetDim_}, {"samples", samples_},
                        {"error", lastError_}};
    applyReadinessContract(j, readiness);
    return j;
  }

  const AudioModelConfig &config() const override { return cfg_; }

 private:
  static std::vector<float> parseFloatVectorFromJson(const nlohmann::json &j) {
    std::vector<float> out;
    if (!j.is_array()) return out;
    for (const auto &v : j) {
      if (v.is_number()) out.push_back(v.get<double>());
    }
    return out;
  }

  AudioModelConfig cfg_;
  int targetDim_;
  phoenix::deployment::RemoteEndpoint endpoint_;
  size_t samples_ = 0;
  std::string lastError_;
};


class AudioServerClientModel : public AudioModel {
 public:
  AudioServerClientModel(AudioModelConfig cfg, int targetDim)
      : cfg_(std::move(cfg)), targetDim_(targetDim > 0 ? targetDim : 128) {}

  std::vector<float> encode(const std::vector<uint8_t> &, int, const std::string &) override {
    lastError_ = "server-client mode expects a client-supplied concept vector";
    return {};
  }
  std::vector<float> encodeContext(const std::vector<uint8_t> &, int, const std::string &, const std::vector<bool> &) override {
    lastError_ = "server-client mode expects a client-supplied concept vector";
    return {};
  }
  std::vector<float> encodeTarget(const std::vector<uint8_t> &, int, const std::string &, const std::vector<int> &) override {
    lastError_ = "server-client mode expects a client-supplied concept vector";
    return {};
  }
  std::vector<float> predictTarget(const std::vector<float> &contextRepr, const std::vector<int> &) override {
    return std::vector<float>(contextRepr.begin(), contextRepr.end());
  }
  float adapt(const std::vector<uint8_t> &, int, const std::string &, int, float) override {
    lastError_ = "server-client mode does not support adaptation";
    return -1.0f;
  }
  float contrastiveAdapt(const std::vector<uint8_t> &, int, const std::string &, const std::vector<float> &, float) override {
    lastError_ = "server-client mode does not support adaptation";
    return -1.0f;
  }
  std::vector<uint8_t> decode(const std::vector<float> &, const std::string &, size_t) override {
    lastError_ = "server-client mode expects a client-supplied decoded payload";
    return {};
  }
  nlohmann::json status() const override {
    const ReadinessContract readiness = evaluateReadiness(
        "server-client", "server-client", "client-side",
        /*artifactReady=*/false, /*runtimeReady=*/false,
        "server-client: expects client concept vectors");
    nlohmann::json j = {{"id", cfg_.id}, {"arch", cfg_.arch},
                        {"backend", kind_.empty() ? std::string("server-client") : kind_},
                        {"targetDim", targetDim_},
                        {"error", "server-client: expects client concept vectors"}};
    applyReadinessContract(j, readiness);
    return j;
  }
  const AudioModelConfig &config() const override { return cfg_; }

 private:
  AudioModelConfig cfg_;
  int targetDim_;
  std::string lastError_;
};

class AudioUnavailableModel : public AudioModel {
 public:
  AudioUnavailableModel(AudioModelConfig cfg, int targetDim, std::string reason,
                        std::string requested = "unavailable")
      : cfg_(std::move(cfg)), targetDim_(targetDim > 0 ? targetDim : 128),
        reason_(std::move(reason)), requested_(std::move(requested)) {}

  std::vector<float> encode(const std::vector<uint8_t> &, int, const std::string &) override { return {}; }
  std::vector<float> encodeContext(const std::vector<uint8_t> &, int, const std::string &, const std::vector<bool> &) override { return {}; }
  std::vector<float> encodeTarget(const std::vector<uint8_t> &, int, const std::string &, const std::vector<int> &) override { return {}; }
  std::vector<float> predictTarget(const std::vector<float> &, const std::vector<int> &) override { return {}; }
  float adapt(const std::vector<uint8_t> &, int, const std::string &, int, float) override { return -1.0f; }
  float contrastiveAdapt(const std::vector<uint8_t> &, int, const std::string &, const std::vector<float> &, float) override { return -1.0f; }
  std::vector<uint8_t> decode(const std::vector<float> &, const std::string &, size_t) override { return {}; }
  nlohmann::json status() const override {
    const ReadinessContract readiness = evaluateReadiness(
        requested_, "unavailable", "unavailable", /*artifactReady=*/false,
        /*runtimeReady=*/false, reason_);
    nlohmann::json j = {{"id", cfg_.id}, {"arch", cfg_.arch},
                        {"backend", kind_.empty() ? std::string("unavailable") : kind_},
                        {"targetDim", targetDim_}, {"error", reason_}};
    applyReadinessContract(j, readiness);
    return j;
  }
  const AudioModelConfig &config() const override { return cfg_; }

 private:
  AudioModelConfig cfg_;
  int targetDim_;
  std::string reason_;
  std::string requested_;
};

class AudioLocalOnnxModel : public AudioModel {
 public:
  AudioLocalOnnxModel(AudioModelConfig cfg, int targetDim, bool gpuRequested,
                      std::string requested = "cpu")
      : cfg_(std::move(cfg)), targetDim_(targetDim > 0 ? targetDim : 128),
        gpu_(false), gpuRequested_(gpuRequested),
        requested_(std::move(requested)),
        modelPath_(resolveOnnxModelPath("encoder", speechIjepaDir(cfg_.id))),
        decoderPath_(resolveOnnxModelPath("decoder", speechIjepaDir(cfg_.id))) {
    loadManifest("encoder", encoderInputName_, encoderOutputName_, encoderInputShape_, encoderOutputShape_, conceptDim_);
    loadManifest("decoder", decoderInputName_, decoderOutputName_, decoderInputShape_, decoderOutputShape_, conceptDim_);
    if (conceptDim_ <= 0) conceptDim_ = kEncoderOutputDim;

    /* v10.1 unified readiness contract: a declared gpu/bpu audio cell keeps
       executing on the CPU ONNX runner (the vision GPU path is the only one
       gated on the real provider/VRAM probe in this round), and reports that
       fallback explicitly instead of silently dropping the request. */
    gpuDecision_ = decideOnnxGpuForModel(modelPath_);
    if (requested_ == "gpu") {
      fallbackReason_ =
          gpuDecision_.usable
              ? "audio-gpu-not-enabled: vision-only GPU rollout (provider=" +
                    gpuDecision_.provider + ")"
              : "declared gpu unavailable: " + gpuDecision_.reason;
    } else if (requested_ == "bpu") {
      fallbackReason_ =
          "declared bpu unavailable: RDK X5 hbDNN runtime/compiled .bin not "
          "present on this host; selected cpu/onnx-runner";
    }
  }

  std::vector<float> encode(const std::vector<uint8_t> &audioBytes, int sampleRate,
                            const std::string &mimeType) override {
    if (modelPath_.empty()) {
      lastError_ = "local ONNX audio encoder model (best.onnx) is not configured";
      return {};
    }
    auto samples = preprocessAudio(audioBytes, sampleRate, mimeType);
    auto input = prepareInput(samples, {});

    auto result = runLocalOnnx(modelPath_, encoderInputName_, encoderInputShape_, input,
                               encoderOutputName_, encoderOutputShape_, gpu_);
    if (!result.value("ok", false)) {
      lastError_ = result.value("error", std::string("local ONNX audio encode failed"));
      return {};
    }
    auto values = result.value("floats", std::vector<float>{});
    if (static_cast<int>(values.size()) != conceptDim_) {
      lastError_ = "ONNX audio encoder output dimension mismatch";
      return {};
    }
    if (targetDim_ != conceptDim_) {
      values = phoenix::multimodal::projectToDimension(values, static_cast<size_t>(targetDim_), 0x41554449U);
    }
    ++samples_;
    lastError_.clear();
    return phoenix::multimodal::normalizeVector(values);
  }

  std::vector<float> encodeContext(const std::vector<uint8_t> &audioBytes, int sampleRate,
                                   const std::string &mimeType, const std::vector<bool> &mask) override {
    if (modelPath_.empty()) {
      lastError_ = "local ONNX audio encoder model (best.onnx) is not configured";
      return {};
    }
    auto samples = preprocessAudio(audioBytes, sampleRate, mimeType);
    auto input = prepareInput(samples, mask);
    auto result = runLocalOnnx(modelPath_, encoderInputName_, encoderInputShape_, input,
                               encoderOutputName_, encoderOutputShape_, gpu_);
    if (!result.value("ok", false)) {
      lastError_ = result.value("error", std::string("local ONNX audio encode failed"));
      return {};
    }
    auto values = result.value("floats", std::vector<float>{});
    if (targetDim_ != conceptDim_) {
      values = phoenix::multimodal::projectToDimension(values, static_cast<size_t>(targetDim_), 0x41554449U);
    }
    return phoenix::multimodal::normalizeVector(values);
  }

  std::vector<float> encodeTarget(const std::vector<uint8_t> &audioBytes, int sampleRate,
                                  const std::string &mimeType, const std::vector<int> &windowIndices) override {
    auto samples = preprocessAudio(audioBytes, sampleRate, mimeType);
    const int windows = countWindows(static_cast<int>(samples.size()));
    std::vector<bool> mask;
    if (!windowIndices.empty()) {
      mask.assign(static_cast<size_t>(windows), false);
      for (int idx : windowIndices) {
        if (idx >= 0 && idx < windows) mask[static_cast<size_t>(idx)] = true;
      }
    }
    return encodeContext(audioBytes, sampleRate, mimeType, mask);
  }

  std::vector<float> predictTarget(const std::vector<float> &contextRepr, const std::vector<int> &) override {
    if (contextRepr.size() != static_cast<size_t>(targetDim_)) {
      lastError_ = "predictor input dimension mismatch";
      return {};
    }
    return std::vector<float>(contextRepr.begin(), contextRepr.end());
  }

  float adapt(const std::vector<uint8_t> &, int, const std::string &, int, float) override {
    lastError_ = "local ONNX audio model does not support adaptation";
    return -1.0f;
  }

  float contrastiveAdapt(const std::vector<uint8_t> &, int, const std::string &, const std::vector<float> &, float) override {
    lastError_ = "local ONNX audio model does not support contrastive adaptation";
    return -1.0f;
  }

  std::vector<uint8_t> decode(const std::vector<float> &conceptVector,
                              const std::string &mimeType,
                              size_t lengthHint) override {
    if (decoderPath_.empty()) {
      lastError_ = "local ONNX audio decoder model (best.onnx) is not configured";
      return {};
    }
    std::vector<float> decoderConcept = conceptVector;
    if (static_cast<int>(decoderConcept.size()) != conceptDim_) {
      decoderConcept = phoenix::multimodal::projectToDimension(decoderConcept, static_cast<size_t>(conceptDim_), 0x1DEA);
    }

    auto result = runLocalOnnx(decoderPath_, decoderInputName_, decoderInputShape_, decoderConcept,
                               decoderOutputName_, decoderOutputShape_, gpu_);
    if (!result.value("ok", false)) {
      lastError_ = result.value("error", std::string("local ONNX audio decode failed"));
      return {};
    }
    auto values = result.value("floats", std::vector<float>{});

    const size_t targetLen = lengthHint > 0 ? lengthHint : static_cast<size_t>(cfg_.sampleRate);
    std::vector<float> waveform(targetLen, 0.0f);
    const size_t toCopy = std::min(values.size(), targetLen);
    std::copy(values.begin(), values.begin() + toCopy, waveform.begin());

    std::vector<uint8_t> raw(targetLen);
    for (size_t i = 0; i < targetLen; ++i) {
      float norm = (waveform[i] + 1.0f) * 127.5f;
      raw[i] = static_cast<uint8_t>(std::max(0.0f, std::min(255.0f, norm)));
    }

    if (mimeType == "audio/wav") {
      auto header = buildWavHeader(static_cast<uint32_t>(targetLen), static_cast<uint32_t>(cfg_.sampleRate));
      std::vector<uint8_t> out;
      out.reserve(header.size() + raw.size());
      out.insert(out.end(), header.begin(), header.end());
      out.insert(out.end(), raw.begin(), raw.end());
      ++samples_;
      lastError_.clear();
      return out;
    }

    ++samples_;
    lastError_.clear();
    return raw;
  }

  nlohmann::json status() const override {
    std::error_code ec;
    bool modelReady = !modelPath_.empty() && std::filesystem::is_regular_file(modelPath_, ec);
    bool decoderReady = !decoderPath_.empty() && std::filesystem::is_regular_file(decoderPath_, ec);
    const bool artifactReady = kind_ == "audio-decoder" ? decoderReady : modelReady;
    /* v10.2 audio readiness fix: ready must mean "the shipped pair actually
       loads and runs", not "python printed a line after importing onnxruntime".
       The probe is bounded (5 s) and cached once per process, so a 649-config
       matrix run pays for it once. */
    const AudioOnnxProbeResult probe =
        cachedAudioOnnxPipelineProbe(modelPath_, decoderPath_, 5000);
    const bool runtimeReady = probe.runtimeReady;
    const std::string selected = "cpu";
    const ReadinessContract readiness = evaluateReadiness(
        requested_, selected, "onnx-runner", artifactReady, runtimeReady,
        fallbackReason_);
    std::string backend = kind_.empty() ? std::string("local-onnx") : kind_;
    nlohmann::json j = {{"id", cfg_.id},
                        {"arch", cfg_.arch},
                        {"backend", backend},
                        {"gpuRequested", gpuRequested_},
                        {"gpuProviderAvailable", gpuDecision_.providerAvailable},
                        {"gpuProvider", gpuDecision_.provider},
                        {"gpuFreeVramMiB", gpuDecision_.freeVramMiB},
                        {"gpuNeededMiB", gpuDecision_.neededMiB},
                        {"gpuHeadroomMiB", gpuDecision_.headroomMiB},
                        {"gpuDecision", gpuDecision_.reason},
                        {"probeCached", probe.cached},
                        {"probeElapsedMs", probe.elapsedMs},
                        {"probeEncoderFinite", probe.encoderFinite},
                        {"probeDecoderFinite", probe.decoderFinite},
                        {"probeDistinctConcepts", probe.distinctConcepts},
                        {"probeDetail", probe.detail},
                        {"sampleRate", cfg_.sampleRate},
                        {"targetDim", targetDim_},
                        {"conceptDim", conceptDim_},
                        {"samples", samples_},
                        {"modelPath", modelPath_},
                        {"decoderPath", decoderPath_},
                        {"decoderReady", decoderReady},
                        {"error", lastError_.empty() ? probe.detail : lastError_}};
    applyReadinessContract(j, readiness);
    return j;
  }

  const AudioModelConfig &config() const override { return cfg_; }

 private:
  std::vector<float> preprocessAudio(const std::vector<uint8_t> &payload,
                                     int sampleRate,
                                     const std::string &mimeType) const {
    size_t offset = 0;
    if (mimeType == "audio/wav" && payload.size() >= 4) {
      if (payload[0] == 'R' && payload[1] == 'I' && payload[2] == 'F' && payload[3] == 'F') {
        offset = 44;
      }
    }
    if (offset > payload.size()) offset = payload.size();

    std::vector<float> samples(payload.size() - offset);
    for (size_t i = 0; i < samples.size(); ++i) {
      samples[i] = (static_cast<float>(payload[offset + i]) / 127.5f) - 1.0f;
    }

    if (sampleRate > 0 && sampleRate != cfg_.sampleRate && !samples.empty()) {
      const float ratio = static_cast<float>(cfg_.sampleRate) / static_cast<float>(sampleRate);
      const size_t outLen = static_cast<size_t>(static_cast<float>(samples.size()) * ratio + 0.5f);
      if (outLen > 0) {
        std::vector<float> resampled(outLen);
        for (size_t i = 0; i < outLen; ++i) {
          const float src = static_cast<float>(i) / ratio;
          const size_t lo = static_cast<size_t>(std::floor(src));
          const size_t hi = std::min(lo + 1, samples.size() - 1);
          const float frac = src - static_cast<float>(lo);
          resampled[i] = samples[lo] * (1.0f - frac) + samples[hi] * frac;
        }
        samples = std::move(resampled);
      }
    }
    return samples;
  }

  int countWindows(int sampleCount) const {
    if (sampleCount < cfg_.windowSamples) return 0;
    return 1 + (sampleCount - cfg_.windowSamples) / cfg_.strideSamples;
  }

  std::vector<float> prepareInput(const std::vector<float> &samples,
                                  const std::vector<bool> &mask) const {
    std::vector<float> masked = samples;
    const int windows = countWindows(static_cast<int>(masked.size()));
    if (!mask.empty()) {
      for (int w = 0; w < windows; ++w) {
        if (w < static_cast<int>(mask.size()) && mask[static_cast<size_t>(w)]) continue;
        const int start = w * cfg_.strideSamples;
        for (int k = 0; k < cfg_.windowSamples; ++k) {
          const size_t idx = static_cast<size_t>(start + k);
          if (idx < masked.size()) masked[idx] = 0.0f;
        }
      }
    }

    std::vector<float> input(static_cast<size_t>(kFixedInputSamples), 0.0f);
    const size_t toCopy = std::min(masked.size(), static_cast<size_t>(kFixedInputSamples));
    std::copy(masked.begin(), masked.begin() + toCopy, input.begin());
    return input;
  }

  static std::vector<uint8_t> buildWavHeader(uint32_t dataSize, uint32_t sampleRate,
                                             uint16_t numChannels = 1, uint16_t bitsPerSample = 8) {
    std::vector<uint8_t> header(44, 0);
    const uint16_t audioFormat = 1;
    const uint32_t byteRate = sampleRate * numChannels * bitsPerSample / 8;
    const uint16_t blockAlign = numChannels * bitsPerSample / 8;

    auto write4 = [&](size_t off, uint32_t v) {
      header[off] = static_cast<uint8_t>(v & 0xff);
      header[off + 1] = static_cast<uint8_t>((v >> 8) & 0xff);
      header[off + 2] = static_cast<uint8_t>((v >> 16) & 0xff);
      header[off + 3] = static_cast<uint8_t>((v >> 24) & 0xff);
    };
    auto write2 = [&](size_t off, uint16_t v) {
      header[off] = static_cast<uint8_t>(v & 0xff);
      header[off + 1] = static_cast<uint8_t>((v >> 8) & 0xff);
    };

    header[0] = 'R'; header[1] = 'I'; header[2] = 'F'; header[3] = 'F';
    write4(4, 36 + dataSize);
    header[8] = 'W'; header[9] = 'A'; header[10] = 'V'; header[11] = 'E';
    header[12] = 'f'; header[13] = 'm'; header[14] = 't'; header[15] = ' ';
    write4(16, 16);
    write2(20, audioFormat);
    write2(22, numChannels);
    write4(24, sampleRate);
    write4(28, byteRate);
    write2(32, blockAlign);
    write2(34, bitsPerSample);
    header[36] = 'd'; header[37] = 'a'; header[38] = 't'; header[39] = 'a';
    write4(40, dataSize);
    return header;
  }

  void loadManifest(const std::string &kind, std::string &inputName, std::string &outputName,
                    std::vector<int> &inputShape, std::vector<int> &outputShape, int &conceptDim) {
    std::error_code ec;
    const std::string &path = (kind == "encoder") ? modelPath_ : decoderPath_;
    if (path.empty()) return;
    auto dir = std::filesystem::path(path).parent_path();
    auto manifest = readModelManifest(dir);
    if (!manifest.is_object()) return;
    inputName = manifest.value("input_name", kind == "encoder" ? "waveform" : "concept");
    outputName = manifest.value("output_name", kind == "encoder" ? "concept" : "reconstruction");
    if (manifest.contains("input_shape") && manifest["input_shape"].is_array())
      inputShape = manifest["input_shape"].get<std::vector<int>>();
    if (manifest.contains("output_shape") && manifest["output_shape"].is_array())
      outputShape = manifest["output_shape"].get<std::vector<int>>();
    if (manifest.contains("concept_dim") && manifest["concept_dim"].is_number())
      conceptDim = manifest["concept_dim"].get<int>();
    if (inputShape.empty())
      inputShape = (kind == "encoder") ? std::vector<int>{1, 1, 1, kFixedInputSamples}
                                         : std::vector<int>{1, conceptDim, 1, 1};
    if (outputShape.empty())
      outputShape = (kind == "encoder") ? std::vector<int>{1, conceptDim, 1, 1}
                                          : std::vector<int>{1, 1, 1, kDecoderOutputSamples};
  }

  AudioModelConfig cfg_;
  int targetDim_;
  bool gpu_;
  bool gpuRequested_ = false;
  std::string requested_ = "cpu";
  GpuDecision gpuDecision_;
  std::string fallbackReason_;
  std::string modelPath_;
  std::string decoderPath_;
  size_t samples_ = 0;
  std::string lastError_;
  std::string encoderInputName_;
  std::string encoderOutputName_;
  std::vector<int> encoderInputShape_;
  std::vector<int> encoderOutputShape_;
  std::string decoderInputName_;
  std::string decoderOutputName_;
  std::vector<int> decoderInputShape_;
  std::vector<int> decoderOutputShape_;
  int conceptDim_ = 0;
};

static bool bpuModelAvailable(const std::string &variantId) {
  using phoenix::deployment::LocalBackendType;
  std::error_code ec;
  if (!rdk_x5_bpu::available()) return false;
  auto ijepaDir = std::filesystem::path("runtime_store") / "models" / "ijepa" / variantId;
  auto additiveBpuDir = std::filesystem::path("runtime_store") / "models" / "additive_jepa" / variantId;
  return std::filesystem::is_regular_file(ijepaDir / "best.bin", ec) ||
         std::filesystem::is_regular_file(ijepaDir / "model_encoder.bin", ec) ||
         std::filesystem::is_regular_file(ijepaDir / "model_decoder.bin", ec) ||
         std::filesystem::is_regular_file(additiveBpuDir / "best.bin", ec) ||
         std::filesystem::is_regular_file(additiveBpuDir / "model_encoder.bin", ec) ||
         std::filesystem::is_regular_file(additiveBpuDir / "model_decoder.bin", ec);
}

/* v10.2 audio readiness fix (2026-11-25): the historical probe here was
   `python -c "import onnxruntime"` and treated a *printed line* as success.
   The import is silent, so it always failed and the factory always fell back
   to the deterministic CPU model even though the shipped
   additive_jepa/speech_{encoder,decoder}/best.onnx pair runs on CPU (4/4 finite,
   4 distinct concepts: doc/v10.1/why_reconsiderations.md §3.4).

   Readiness is now proven by actually loading both ONNX sessions and running
   one deterministic encode+decode through `probeAudioOnnxPipeline` (bounded
   5 s through phoenix::subprocess::run, cached once per process in
   local_onnx.cpp).  The old unbounded `_popen` + `fgets()` probe - which hung
   the 2026-11-22 DeploymentMatrix shard because it had no timeout - is gone. */
static phoenix::deployment::LocalBackendType detectLocalBackend(const std::string &variantId) {
  using phoenix::deployment::LocalBackendType;
  std::error_code ec;
  if (bpuModelAvailable(variantId)) return LocalBackendType::Bpu;
  auto additiveDir = std::filesystem::path("runtime_store") / "models" / "additive_jepa" / variantId;
  if (std::filesystem::is_regular_file(additiveDir / "best.onnx", ec)) {
    return LocalBackendType::Cpu;
  }
  return LocalBackendType::Auto;
}

static phoenix::deployment::LocalBackendType chooseLocalBackend(
    const std::string &variantId, const phoenix::deployment::ModelDeploymentRecord &record) {
  auto backend = record.localBackend;
  if (backend == phoenix::deployment::LocalBackendType::Auto) {
    backend = detectLocalBackend(variantId);
  }
  return backend;
}

}  // namespace

/**
 * @brief Factory that selects a local HBDNN, remote, server-client, or ONNX
 *        audio world model.
 *
 * Preference order:
 *   1. Server-client: the client runs the model and only sends concept vectors.
 *   2. Remote edge endpoint (when configured).
 *   3. Local backend from model_deployment.localBackend (cpu/gpu/bpu/js).
 *   4. Unavailable model if no model files are present.
 */
std::unique_ptr<AudioModel> createAudioModel(
    const std::string &variantId, int targetDim, const std::string & /*backend*/) {
  const auto *v = findAudioModelVariant(variantId);
  if (!v) {
    AudioModelConfig unknownCfg;
    unknownCfg.id = variantId;
    unknownCfg.arch = "unknown";
    return std::make_unique<AudioUnavailableModel>(
        unknownCfg, targetDim, "unknown audio variant: " + variantId);
  }

  const auto &deployment = phoenix::deployment::ModelDeploymentConfig::instance().speech();
  /* Unified readiness contract: carry the declared backend into every model so
     a bpu/gpu -> cpu fallback is reported (requested, selected, fallbackUsed,
     reason) rather than silently forgotten. */
  const std::string requested =
      phoenix::deployment::localBackendTypeToString(deployment.localBackend);

  if (deployment.placement == phoenix::deployment::ModelPlacement::ServerClient) {
    return std::make_unique<AudioServerClientModel>(*v, targetDim);
  }

  if (deployment.placement == phoenix::deployment::ModelPlacement::Remote) {
    if (deployment.remote.url.empty()) {
      return std::make_unique<AudioUnavailableModel>(
          *v, targetDim, "remote audio placement configured but remote.url is empty",
          "remote");
    }
    return std::make_unique<AudioRemoteModel>(*v, targetDim, deployment.remote);
  }

  auto backend = chooseLocalBackend(speechIjepaDir(variantId), deployment);
  if (backend == phoenix::deployment::LocalBackendType::Bpu) {
#if PHOENIX_EDGE_SPEECH_ENABLED
    auto hbdnn = std::make_unique<AudioHbdnnModel>(*v, targetDim, requested);
    if (hbdnn->status().value("artifactReady", false) &&
        hbdnn->status().value("runtimeReady", false)) {
      return hbdnn;
    }
#endif
    // Graceful fallback: if the BPU runtime or compiled .bin is unavailable,
    // use the local ONNX model; if that is missing too, the deterministic CPU
    // fallback keeps the deployment feasible without a model (the factory
    // contract: the CPU fallback is the last resort, not Unavailable).
    std::error_code ec;
    auto additiveDir = std::filesystem::path("runtime_store") / "models" / "additive_jepa" / speechIjepaDir(variantId);
    if (std::filesystem::is_regular_file(additiveDir / "best.onnx", ec)) {
      return std::make_unique<AudioLocalOnnxModel>(*v, targetDim, false, requested);
    }
    return std::make_unique<AudioFallbackModel>(*v, targetDim, requested);
  }

  if (backend == phoenix::deployment::LocalBackendType::Cpu ||
      backend == phoenix::deployment::LocalBackendType::Gpu) {
    bool gpu = backend == phoenix::deployment::LocalBackendType::Gpu;
    auto onnx = std::make_unique<AudioLocalOnnxModel>(*v, targetDim, gpu, requested);
    /* Selection must use capability, not the readiness POLICY: under strict
       mode a bpu/gpu fallback reports ready=false but the ONNX runtime is
       still the selected (and usable) model. */
    const auto status = onnx->status();
    if (status.value("artifactReady", false) &&
        status.value("runtimeReady", false)) {
      return onnx;
    }
    return std::make_unique<AudioFallbackModel>(*v, targetDim, requested);
  }

  if (backend == phoenix::deployment::LocalBackendType::Js) {
    return std::make_unique<AudioFallbackModel>(*v, targetDim, requested);
  }

  if (backend == phoenix::deployment::LocalBackendType::Auto) {
    auto bpu = std::make_unique<AudioHbdnnModel>(*v, targetDim, requested);
    const auto bpuStatus = bpu->status();
    if (bpuStatus.value("artifactReady", false) &&
        bpuStatus.value("runtimeReady", false)) {
      return bpu;
    }
    auto onnx = std::make_unique<AudioLocalOnnxModel>(*v, targetDim, false, requested);
    const auto onnxStatus = onnx->status();
    if (onnxStatus.value("artifactReady", false) &&
        onnxStatus.value("runtimeReady", false)) {
      return onnx;
    }
    return std::make_unique<AudioFallbackModel>(*v, targetDim, requested);
  }

  return std::make_unique<AudioFallbackModel>(*v, targetDim, requested);
}

std::unique_ptr<AudioEncoder> createAudioEncoder(
    const std::string &variantId, int targetDim, const std::string &backend) {
  auto model = createAudioModel(variantId, targetDim, backend);
  if (model) model->kind_ = "audio-encoder";
  return model;
}

std::unique_ptr<AudioDecoder> createAudioDecoder(
    const std::string &variantId, int targetDim, const std::string &backend) {
  auto model = createAudioModel(variantId, targetDim, backend);
  if (model) model->kind_ = "audio-decoder";
  return model;
}

}  // namespace io
}  // namespace phoenix
