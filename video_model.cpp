/* video_model.cpp - video world model factory and fallbacks
 */

#include "video_model.hpp"
#include "io_image_head.hpp"
#include "local_onnx.hpp"
#include "model_deployment.hpp"
#include "phoenix_config.hpp"
#include "rdk_x5_bpu.hpp"
#include "semantic_unit.hpp"

#include <opencv2/imgcodecs.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/dnn.hpp>

#ifndef PHOENIX_EDGE_IMAGE_ENABLED
#define PHOENIX_EDGE_IMAGE_ENABLED 1
#endif

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <numeric>
#include <random>
#include <sstream>
#include <string>

namespace phoenix {
namespace io {

namespace {

constexpr int kDefaultResolution = 224;
constexpr int kDefaultConceptDim = 128;

std::string imageWeightsDir(const std::string &variantId) {
  if (variantId == "video-encoder" || variantId == "video-decoder" ||
      variantId == "vision_encoder") return "vision_encoder";
  if (variantId == "resnet18_224") return "resnet18_224";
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
      std::string("runtime_store/models/bpu_jepa/") + ijepaDir,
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

static std::filesystem::path temporaryOnnxPath() {
  static std::atomic<uint64_t> sequence{0};
  std::error_code ec;
  std::filesystem::path base;
  const char *env = std::getenv("PHOENIX_ONNX_TMP");
  if (env && *env) {
    base = std::filesystem::path(env);
  } else {
    base = std::filesystem::path("build") / "tmp";
  }
  std::filesystem::create_directories(base, ec);
  if (!std::filesystem::is_directory(base, ec)) {
    base = std::filesystem::temp_directory_path(ec);
  }
  return base / ("phoenix-onnx-image-" + std::to_string(sequence.fetch_add(1)));
}

static std::string pythonExecutable() {
  std::error_code ec;
  const char *env = std::getenv("PHOENIX_PYTHON");
  if (env && *env) return std::string(env);
  const std::vector<std::string> candidates = {
      "Python314/python", "Python314/python.exe", "Python314/pythonw.exe",
      "python3", "python", "py"};
  for (const auto &c : candidates) {
    if (std::filesystem::is_regular_file(c, ec))
      return std::filesystem::absolute(c, ec).string();
  }
  return "python3";
}

static std::string toShapeString(const std::vector<int> &shape) {
  std::ostringstream oss;
  for (size_t i = 0; i < shape.size(); ++i) {
    if (i) oss << "x";
    oss << shape[i];
  }
  return oss.str();
}

static nlohmann::json runLocalOnnx(
    const std::string &modelPath,
    const std::string &inputName,
    const std::vector<int> &inputShape,
    const std::vector<float> &inputFloats,
    const std::string &outputName,
    const std::vector<int> &outputShape,
    bool gpu) {
  std::error_code ec;
  const auto inPath = temporaryOnnxPath().replace_extension(".in");
  const auto outPath = temporaryOnnxPath().replace_extension(".out");

  {
    std::ofstream out(inPath, std::ios::binary | std::ios::trunc);
    if (!out) {
      return {{"ok", false}, {"error", "failed to write ONNX input binary"}};
    }
    out.write(reinterpret_cast<const char *>(inputFloats.data()),
              static_cast<std::streamsize>(inputFloats.size() * sizeof(float)));
  }

  const std::string py = pythonExecutable();
  if (py.find_first_of(" \t") != std::string::npos) {
    std::filesystem::remove(inPath, ec);
    return {{"ok", false}, {"error", "python executable path contains spaces; set PHOENIX_PYTHON"}};
  }
  auto quoteIfNeeded = [](const std::string &s) -> std::string {
    if (s.find_first_of(" \t\"&|<>^%;") == std::string::npos) return s;
    std::string out;
    out.push_back('\"');
    for (char c : s) {
      if (c == '\"') out.push_back('\"');
      out.push_back(c);
    }
    out.push_back('\"');
    return out;
  };

  std::ostringstream cmd;
  cmd << py << " "
      << "tools/local_onnx_runner.py "
      << "--model " << quoteIfNeeded(modelPath) << " "
      << "--input " << quoteIfNeeded(inPath.string()) << " "
      << "--input-name " << quoteIfNeeded(inputName) << " "
      << "--input-shape " << toShapeString(inputShape) << " "
      << "--output " << quoteIfNeeded(outPath.string()) << " "
      << "--output-name " << quoteIfNeeded(outputName) << " "
      << "--output-shape " << toShapeString(outputShape);
  if (gpu) cmd << " --gpu";

  std::string outputJson;
  FILE *pipe = _popen(cmd.str().c_str(), "r");
  if (!pipe) {
    std::filesystem::remove(inPath, ec);
    return {{"ok", false}, {"error", "failed to start local ONNX runner"}};
  }
  char buffer[4096];
  while (fgets(buffer, sizeof(buffer), pipe) != nullptr) {
    outputJson += buffer;
  }
  const int rc = _pclose(pipe);
  std::filesystem::remove(inPath, ec);

  if (outputJson.empty()) {
    return {{"ok", false}, {"error", "local ONNX runner produced no output"}};
  }
  auto result = nlohmann::json::parse(outputJson, nullptr, false);
  if (result.is_discarded()) {
    return {{"ok", false}, {"error", "local ONNX runner returned invalid JSON"}, {"raw", outputJson}};
  }
  if (!result.value("ok", false) || rc != 0) {
    return result;
  }

  std::ifstream in(outPath, std::ios::binary);
  if (!in) {
    return {{"ok", false}, {"error", "local ONNX runner did not write output file"}};
  }
  const size_t expected = static_cast<size_t>(std::accumulate(outputShape.begin(), outputShape.end(), 1, std::multiplies<int>()));
  std::vector<float> outputFloats(expected);
  in.read(reinterpret_cast<char *>(outputFloats.data()),
          static_cast<std::streamsize>(expected * sizeof(float)));
  if (!in) {
    return {{"ok", false}, {"error", "failed to read ONNX output binary"}};
  }
  std::filesystem::remove(outPath, ec);
  result["floats"] = std::move(outputFloats);
  return result;
}

class VideoFallbackModel : public VideoModel {
 public:
  VideoFallbackModel(VideoModelConfig cfg, int targetDim,
                     std::string requested = "cpu")
      : cfg_(std::move(cfg)),
        targetDim_(targetDim > 0 ? targetDim : kDefaultConceptDim),
        requested_(std::move(requested)) {}

  std::vector<float> encode(const std::vector<uint8_t> &, int, int, const std::string &) override {
    lastError_ = "no compiled image model available; deterministic image fallback returns empty concept";
    return {};
  }

  std::vector<float> encodeContext(const std::vector<uint8_t> &, int, int, const std::string &, const std::vector<bool> &) override { return {}; }
  std::vector<float> encodeTarget(const std::vector<uint8_t> &, int, int, const std::string &, const std::vector<int> &) override { return {}; }
  std::vector<float> predictTarget(const std::vector<float> &, const std::vector<int> &) override { return {}; }

  float adapt(const std::vector<uint8_t> &, int, int, const std::string &, int, float) override {
    lastError_ = "fallback model does not support adaptation";
    return -1.0f;
  }

  std::vector<uint8_t> decode(const std::vector<float> &, const std::string &) override {
    lastError_ = "no compiled image decoder available";
    return {};
  }

  nlohmann::json status() const override {
    const ReadinessContract readiness = evaluateReadiness(
        requested_, "cpu", "fallback", /*artifactReady=*/false,
        /*runtimeReady=*/true,
        "deterministic-cpu-fallback: no compiled image artifact");
    nlohmann::json j = {{"id", cfg_.id}, {"arch", cfg_.arch},
                        {"backend", kind_.empty() ? std::string("fallback") : kind_},
                        {"resolution", cfg_.resolution}, {"targetDim", targetDim_},
                        {"samples", samples_}, {"error", lastError_}};
    applyReadinessContract(j, readiness);
    return j;
  }

  const VideoModelConfig &config() const override { return cfg_; }

 private:
  VideoModelConfig cfg_;
  int targetDim_;
  std::string requested_;
  size_t samples_ = 0;
  mutable std::string lastError_;
};

class VideoUnavailableModel : public VideoModel {
 public:
  VideoUnavailableModel(VideoModelConfig cfg, int targetDim, std::string reason,
                        std::string requested = "unavailable")
      : cfg_(std::move(cfg)), targetDim_(targetDim > 0 ? targetDim : kDefaultConceptDim),
        reason_(std::move(reason)), requested_(std::move(requested)) {}

  std::vector<float> encode(const std::vector<uint8_t> &, int, int, const std::string &) override { return {}; }
  std::vector<float> encodeContext(const std::vector<uint8_t> &, int, int, const std::string &, const std::vector<bool> &) override { return {}; }
  std::vector<float> encodeTarget(const std::vector<uint8_t> &, int, int, const std::string &, const std::vector<int> &) override { return {}; }
  std::vector<float> predictTarget(const std::vector<float> &, const std::vector<int> &) override { return {}; }
  float adapt(const std::vector<uint8_t> &, int, int, const std::string &, int, float) override { return -1.0f; }
  std::vector<uint8_t> decode(const std::vector<float> &, const std::string &) override { return {}; }

  nlohmann::json status() const override {
    const ReadinessContract readiness = evaluateReadiness(
        requested_, "unavailable", "unavailable", /*artifactReady=*/false,
        /*runtimeReady=*/false, reason_);
    nlohmann::json j = {{"id", cfg_.id}, {"arch", cfg_.arch},
                        {"backend", kind_.empty() ? std::string("unavailable") : kind_},
                        {"resolution", cfg_.resolution}, {"targetDim", targetDim_},
                        {"samples", samples_}, {"error", reason_}};
    applyReadinessContract(j, readiness);
    return j;
  }

  const VideoModelConfig &config() const override { return cfg_; }

 private:
  VideoModelConfig cfg_;
  int targetDim_;
  std::string reason_;
  std::string requested_;
  size_t samples_ = 0;
};

class VideoServerClientModel : public VideoModel {
 public:
  VideoServerClientModel(VideoModelConfig cfg, int targetDim)
      : cfg_(std::move(cfg)), targetDim_(targetDim > 0 ? targetDim : kDefaultConceptDim) {}

  std::vector<float> encode(const std::vector<uint8_t> &, int, int, const std::string &) override {
    lastError_ = "server-client mode expects a client-supplied concept vector";
    return {};
  }
  std::vector<float> encodeContext(const std::vector<uint8_t> &, int, int, const std::string &, const std::vector<bool> &) override { return {}; }
  std::vector<float> encodeTarget(const std::vector<uint8_t> &, int, int, const std::string &, const std::vector<int> &) override { return {}; }
  std::vector<float> predictTarget(const std::vector<float> &contextRepr, const std::vector<int> &) override { return contextRepr; }
  float adapt(const std::vector<uint8_t> &, int, int, const std::string &, int, float) override {
    lastError_ = "server-client mode does not support adaptation";
    return -1.0f;
  }
  std::vector<uint8_t> decode(const std::vector<float> &, const std::string &) override {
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
                        {"resolution", cfg_.resolution}, {"targetDim", targetDim_},
                        {"samples", samples_},
                        {"error", "server-client: expects client concept vectors"}};
    applyReadinessContract(j, readiness);
    return j;
  }
  const VideoModelConfig &config() const override { return cfg_; }

 private:
  VideoModelConfig cfg_;
  int targetDim_;
  size_t samples_ = 0;
  mutable std::string lastError_;
};

class VideoRemoteModel : public VideoModel {
 public:
  VideoRemoteModel(VideoModelConfig cfg, int targetDim,
                         const phoenix::deployment::RemoteEndpoint &endpoint)
      : cfg_(std::move(cfg)), targetDim_(targetDim > 0 ? targetDim : kDefaultConceptDim), endpoint_(endpoint) {}

  std::vector<float> encode(const std::vector<uint8_t> &imageBytes,
                            int width,
                            int height,
                            const std::string &mimeType) override {
    nlohmann::json payload;
    payload["modality"] = "image";
    payload["mimeType"] = mimeType;
    payload["width"] = width;
    payload["height"] = height;
    payload["payloadBase64"] = phoenix::deployment::RemoteModelClient::base64Encode(imageBytes);
    payload["conceptDim"] = targetDim_;

    auto result = phoenix::deployment::RemoteModelClient::call(endpoint_, payload);
    if (!result.value("ok", false)) {
      lastError_ = result.value("error", std::string("remote image encode failed"));
      return {};
    }
    auto embedding = parseFloatVectorFromJson(result.value("embedding", nlohmann::json::array()));
    if (static_cast<int>(embedding.size()) != targetDim_) {
      lastError_ = "remote image embedding dimension mismatch";
      return {};
    }
    ++samples_;
    lastError_.clear();
    return embedding;
  }

  std::vector<float> encodeContext(const std::vector<uint8_t> &imageBytes,
                                   int width,
                                   int height,
                                   const std::string &mimeType,
                                   const std::vector<bool> &) override {
    return encode(imageBytes, width, height, mimeType);
  }

  std::vector<float> encodeTarget(const std::vector<uint8_t> &imageBytes,
                                  int width,
                                  int height,
                                  const std::string &mimeType,
                                  const std::vector<int> &) override {
    return encode(imageBytes, width, height, mimeType);
  }

  std::vector<float> predictTarget(const std::vector<float> &contextRepr, const std::vector<int> &) override { return contextRepr; }
  float adapt(const std::vector<uint8_t> &, int, int, const std::string &, int, float) override {
    lastError_ = "remote runtime adaptation is not supported";
    return -1.0f;
  }

  std::vector<uint8_t> decode(const std::vector<float> &conceptVector, const std::string &mimeType) override {
    nlohmann::json payload;
    payload["modality"] = "image";
    payload["decode"] = true;
    payload["mimeType"] = mimeType;
    payload["conceptVector"] = conceptVector;

    auto result = phoenix::deployment::RemoteModelClient::call(endpoint_, payload);
    if (!result.value("ok", false)) {
      lastError_ = result.value("error", std::string("remote image decode failed"));
      return {};
    }
    auto encoded = result.value("payloadBase64", std::string());
    if (encoded.empty()) {
      lastError_ = "remote image decode returned empty payload";
      return {};
    }
    auto decoded = phoenix::deployment::RemoteModelClient::base64Decode(encoded);
    if (decoded.empty() && !encoded.empty()) {
      lastError_ = "remote image decode returned invalid base64";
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
                        {"resolution", cfg_.resolution}, {"targetDim", targetDim_},
                        {"samples", samples_}, {"error", lastError_}};
    applyReadinessContract(j, readiness);
    return j;
  }

  const VideoModelConfig &config() const override { return cfg_; }

 private:
  static std::vector<float> parseFloatVectorFromJson(const nlohmann::json &j) {
    std::vector<float> out;
    if (!j.is_array()) return out;
    for (const auto &v : j) {
      if (v.is_number()) out.push_back(v.get<double>());
    }
    return out;
  }

  VideoModelConfig cfg_;
  int targetDim_;
  phoenix::deployment::RemoteEndpoint endpoint_;
  size_t samples_ = 0;
  mutable std::string lastError_;
};

/* ---------------------------------------------------------------------------
   PIL-exact bicubic resampler (used ONLY by the ImageNet-eval-crop variant).

   The measured image-adapter protocol preprocesses with Pillow's BICUBIC
   resize, whose cubic kernel is a=-0.5 with Pillow's coordinate/edge
   semantics.  OpenCV's INTER_CUBIC uses a=-0.75 and different edge handling;
   even though the resulting pixels agree to cosine 0.99986, the 128-d adapter
   concept moves by ~0.7% cosine.  To make the in-product pipeline match the
   protocol reference (and keep the +25.3pp claim verifiable), this implements
   Pillow's Resample.c precompute_coeffs + separable resample for CV_8UC3.
   The legacy variant keeps its historical OpenCV resize path untouched.
   --------------------------------------------------------------------------- */
namespace {

double pilCubicWeight(double x) {
  if (x < 0.0) x = -x;
  if (x < 1.0) return ((1.5 * x - 2.5) * x) * x + 1.0;
  if (x < 2.0) return ((-0.5 * x + 2.5) * x - 4.0) * x + 2.0;
  return 0.0;
}

struct PilFilter {
  std::vector<int> starts;             /* first source index per output pixel */
  std::vector<std::vector<double>> w;  /* normalized weights per output pixel */
};

PilFilter pilPrecompute(int inSize, int outSize) {
  PilFilter f;
  if (inSize <= 0 || outSize <= 0) return f;
  constexpr double kSupport = 2.0; /* Pillow BICUBIC support */
  const double scale = static_cast<double>(inSize) / static_cast<double>(outSize);
  const double filterscale = std::max(1.0, scale);
  const double support = kSupport * filterscale;
  const double ss = 1.0 / filterscale;
  f.starts.resize(outSize);
  f.w.resize(outSize);
  for (int xx = 0; xx < outSize; ++xx) {
    const double center = (xx + 0.5) * scale;
    int xmin = static_cast<int>(std::floor(center - support + 0.5));
    if (xmin < 0) xmin = 0;
    int xmax = static_cast<int>(std::floor(center + support + 0.5));
    if (xmax > inSize) xmax = inSize;
    const int count = xmax - xmin;
    f.starts[xx] = xmin;
    f.w[xx].resize(static_cast<size_t>(count));
    double ww = 0.0;
    for (int x = 0; x < count; ++x) {
      const double w = pilCubicWeight((x + xmin - center + 0.5) * ss);
      f.w[xx][static_cast<size_t>(x)] = w;
      ww += w;
    }
    if (ww != 0.0) {
      for (double &v : f.w[xx]) v /= ww;
    }
  }
  return f;
}

cv::Mat pilBicubicResize(const cv::Mat &src, int outW, int outH) {
  CV_Assert(src.type() == CV_8UC3);
  const PilFilter fx = pilPrecompute(src.cols, outW);
  const PilFilter fy = pilPrecompute(src.rows, outH);
  if (fx.w.empty() || fy.w.empty())
    return cv::Mat();

  std::vector<cv::Mat> chans;
  cv::split(src, chans);
  std::vector<cv::Mat> tmp(3); /* horizontal pass: rows x outW, float */
  for (int c = 0; c < 3; ++c) {
    tmp[c].create(src.rows, outW, CV_32F);
    for (int y = 0; y < src.rows; ++y) {
      const uchar *row = chans[c].ptr<uchar>(y);
      float *out = tmp[c].ptr<float>(y);
      for (int x = 0; x < outW; ++x) {
        double acc = 0.0;
        const int start = fx.starts[x];
        const auto &w = fx.w[x];
        for (size_t i = 0; i < w.size(); ++i)
          acc += static_cast<double>(row[start + static_cast<int>(i)]) * w[i];
        out[x] = static_cast<float>(acc);
      }
    }
  }
  std::vector<cv::Mat> outc(3);
  for (int c = 0; c < 3; ++c) {
    outc[c].create(outH, outW, CV_8U);
    for (int y = 0; y < outH; ++y) {
      const int start = fy.starts[y];
      const auto &w = fy.w[y];
      for (int x = 0; x < outW; ++x) {
        double acc = 0.0;
        for (size_t i = 0; i < w.size(); ++i)
          acc += static_cast<double>(
                     tmp[c].ptr<float>(start + static_cast<int>(i))[x]) *
                 w[i];
        double v = std::floor(acc + 0.5);
        if (v < 0.0) v = 0.0;
        if (v > 255.0) v = 255.0;
        outc[c].ptr<uchar>(y)[x] = static_cast<uchar>(v);
      }
    }
  }
  cv::Mat out;
  cv::merge(outc, out);
  return out;
}

}  // namespace

class VideoLocalOnnxModel : public VideoModel {
 public:
  VideoLocalOnnxModel(VideoModelConfig cfg, int targetDim, bool gpuRequested,
                      std::string requested = "cpu")
      : cfg_(std::move(cfg)), targetDim_(targetDim > 0 ? targetDim : kDefaultConceptDim),
        gpu_(false), gpuRequested_(gpuRequested),
        requested_(std::move(requested)),
        modelPath_(resolveOnnxModelPath("encoder", imageWeightsDir(cfg_.id))),
        decoderPath_(resolveOnnxModelPath("decoder", imageWeightsDir(cfg_.id))) {
    /* Guard (2026-11 io-head): resolveOnnxModelPath() rewrites only the
       "_encoder"/"_decoder" part of the directory name.  A variant whose
       directory has neither (e.g. vision_resnet50_a1_in1k_adapter) makes the
       decoder lookup resolve to the SAME best.onnx as the encoder: status
       would claim decoderReady while decode() feeds a 128-d concept into an
       image encoder.  Never let the decoder be the encoder. */
    if (!decoderPath_.empty() && decoderPath_ == modelPath_) {
      decoderPath_.clear();
    }
    loadManifest("encoder", encoderInputName_, encoderOutputName_, encoderInputShape_, encoderOutputShape_, conceptDim_);
    loadManifest("decoder", decoderInputName_, decoderOutputName_, decoderInputShape_, decoderOutputShape_, conceptDim_);
    configureImageHead();
    if (conceptDim_ <= 0) conceptDim_ = kDefaultConceptDim;
    if (modelPath_.empty()) {
      lastError_ = "local ONNX image encoder model (best.onnx) is not configured";
    }

    /* v10.1 real GPU path (2026-11-26): a declared gpu cell runs on the GPU
       ONLY when onnxruntime exposes a provider AND free VRAM >= needed + 1 GiB
       headroom.  Otherwise it is an explicit cpu/onnx-runner fallback with the
       reason preserved (never a silent request loss, never oversubscription). */
    gpuDecision_ = decideOnnxGpuForModel(modelPath_);
    gpu_ = gpuRequested_ && gpuDecision_.usable;
    if (gpuRequested_ && !gpu_) {
      fallbackReason_ = "declared gpu unavailable: " + gpuDecision_.reason;
    } else if (requested_ == "bpu") {
      fallbackReason_ =
          "declared bpu unavailable: RDK X5 hbDNN runtime/compiled .bin not "
          "present on this host; selected cpu/onnx-runner";
    }
  }

  std::vector<float> encode(const std::vector<uint8_t> &imageBytes,
                            int width,
                            int height,
                            const std::string &mimeType) override {
    if (modelPath_.empty()) {
      lastError_ = "local ONNX image encoder model (best.onnx) is missing";
      return {};
    }
    auto input = prepareImageInput(imageBytes, width, height, mimeType);
    if (input.empty()) {
      if (lastError_.empty()) lastError_ = "local ONNX image encoder preprocessing failed";
      return {};
    }

    auto result = phoenix::io::runLocalOnnx(
        modelPath_, encoderInputName_, encoderInputShape_, input,
        encoderOutputName_, encoderOutputShape_, gpu_);
    if (!result.value("ok", false)) {
      lastError_ = result.value("error", std::string("local ONNX image encode failed"));
      return {};
    }
    auto values = result.value("floats", std::vector<float>{});
    if (static_cast<int>(values.size()) != conceptDim_) {
      lastError_ = "ONNX image encoder output dimension mismatch";
      return {};
    }
    /* 2026-11-22 io-image-head: the trained image head (phoenix.io_head.v1,
       128->128 linear) is applied to the RAW encoder output, i.e. exactly where
       doc/v10.1/io_training.md §7 puts it: after runLocalOnnx() -> `values` and
       before projectToDimension()/normalizeVector().  The head output therefore
       becomes the concept vector every downstream consumer sees (bridge
       SemanticUnit -> ConceptMatrix + image unit rows -> inference pipeline,
       /vision/analyze embedding).  Flag off => this block is a no-op. */
    if (headState_.enabled) {
      if (headState_.require && !headState_.loaded) {
        lastError_ = headState_.error.empty() ? "image head required but not loaded"
                                             : headState_.error;
        return {};
      }
      if (head_ && head_->loaded) {
        if (values.size() == head_->inDim) {
          const std::vector<float> baseline = values;
          std::vector<float> projected = imagehead::apply(*head_, baseline);
          if (projected.size() == baseline.size()) {
            const std::vector<float> baselineUnit = imagehead::l2Normalize(baseline);
            const std::vector<float> headUnit =
                head_->normalize ? imagehead::l2Normalize(projected) : projected;
            values = std::move(projected);
            const double bNorm =
                std::sqrt(imagehead::dot(baseline, baseline));
            const double hNorm = std::sqrt(imagehead::dot(values, values));
            headState_.lastBaselineNorm.store(bNorm);
            headState_.lastOutputNorm.store(hNorm);
            headState_.lastCosineToBaseline.store(
                imagehead::dot(headUnit, baselineUnit));
            headState_.lastOutputHash.store(imagehead::fingerprint(values));
            headState_.applied.fetch_add(1);
          } else {
            headState_.skipped.fetch_add(1);
          }
        } else {
          headState_.skipped.fetch_add(1);
        }
      }
    }
    if (targetDim_ != conceptDim_) {
      values = phoenix::multimodal::projectToDimension(values, static_cast<size_t>(targetDim_), 0x57494D47U);
    }
    ++samples_;
    lastError_.clear();
    return phoenix::multimodal::normalizeVector(values);
  }

  std::vector<float> encodeContext(const std::vector<uint8_t> &imageBytes,
                                   int width,
                                   int height,
                                   const std::string &mimeType,
                                   const std::vector<bool> &) override {
    return encode(imageBytes, width, height, mimeType);
  }

  std::vector<float> encodeTarget(const std::vector<uint8_t> &imageBytes,
                                  int width,
                                  int height,
                                  const std::string &mimeType,
                                  const std::vector<int> &) override {
    return encode(imageBytes, width, height, mimeType);
  }

  std::vector<float> predictTarget(const std::vector<float> &contextRepr, const std::vector<int> &) override {
    return std::vector<float>(contextRepr.begin(), contextRepr.end());
  }

  float adapt(const std::vector<uint8_t> &, int, int, const std::string &, int, float) override {
    lastError_ = "local ONNX image model does not support adaptation";
    return -1.0f;
  }

  std::vector<uint8_t> decode(const std::vector<float> &conceptVector, const std::string &mimeType) override {
    if (decoderPath_.empty()) {
      lastError_ = "local ONNX image decoder model (best.onnx) is not configured";
      return {};
    }
    std::vector<float> decoderConcept = conceptVector;
    if (static_cast<int>(decoderConcept.size()) != conceptDim_) {
      decoderConcept = phoenix::multimodal::projectToDimension(decoderConcept, static_cast<size_t>(conceptDim_), 0x57494D47U);
    }

    auto result = phoenix::io::runLocalOnnx(
        decoderPath_, decoderInputName_, decoderInputShape_, decoderConcept,
        decoderOutputName_, decoderOutputShape_, gpu_);
    if (!result.value("ok", false)) {
      lastError_ = result.value("error", std::string("local ONNX image decode failed"));
      return {};
    }
    auto values = result.value("floats", std::vector<float>{});
    return renderImage(values, mimeType);
  }

  nlohmann::json status() const override {
    std::error_code ec;
    bool modelReady = !modelPath_.empty() && std::filesystem::is_regular_file(modelPath_, ec);
    bool decoderReady = !decoderPath_.empty() && std::filesystem::is_regular_file(decoderPath_, ec);
    const bool artifactReady = kind_ == "video-decoder" ? decoderReady : modelReady;
    const bool runnerReady = onnxRunnerRuntimeAvailable();
    const std::string selected = gpu_ ? "gpu" : "cpu";
    const ReadinessContract readiness =
        evaluateReadiness(requested_, selected, "onnx-runner", artifactReady,
                          runnerReady, fallbackReason_);
    std::string backend = kind_.empty()
                              ? (gpu_ ? std::string("local-gpu") : std::string("local-onnx"))
                              : kind_;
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
                        {"resolution", cfg_.resolution},
                        {"targetDim", targetDim_},
                        {"conceptDim", conceptDim_},
                        {"samples", samples_},
                        {"modelPath", modelPath_},
                        {"decoderPath", decoderPath_},
                        {"imageHead", imagehead::statusJson(headState_)},
                        /* v10.1 maintenance 2026-12-01: warm-encoder seam
                           counters (enabled/attempts/success/fallbacks).
                           Pure counters, no I/O. */
                        {"warmOnnx", phoenix::io::warmOnnxSeamStatus()},
                        {"decoderReady", decoderReady},
                        {"error", lastError_}};
    applyReadinessContract(j, readiness);
    return j;
  }

  const VideoModelConfig &config() const override { return cfg_; }

 private:
  /* 2026-11-22 io-image-head: load the trained image head once, at model
     construction (the same lifetime as conceptDim_/modelPath_).  Flag off =>
     no file is read and encode() is byte-identical to the legacy path.
     2026-11-26 (v10.1 MLP loader): type="mlp" contracts are honoured.  If the
     configured checkpoint (normally the MLP) is inconsistent, fall back to the
     known-good linear checkpoint (io.imageHead.fallbackCheckpoint) instead of
     silently reverting to the baseline concept.  Flag on + neither checkpoint
     usable => fail OPEN (baseline concept + one log line) unless
     io.imageHead.require=true, which fails CLOSED with an encode error. */
  void configureImageHead() {
    const imagehead::Config cfg = imagehead::loadConfig();
    headState_.enabled = cfg.enabled;
    headState_.checkpoint = cfg.checkpoint;
    headState_.fallbackCheckpoint = cfg.fallbackCheckpoint;
    headState_.variants = cfg.variants;
    headState_.require = cfg.require;
    if (!cfg.enabled) return;
    headState_.variantAllowed = imagehead::variantAllowed(cfg, cfg_.id);
    if (!headState_.variantAllowed) {
      std::cout << "[io-image-head] enabled but variant=" << cfg_.id
                << " is not listed in io.imageHead.variants=" << cfg.variants
                << " -> baseline concept" << std::endl;
      return;
    }
    auto head = std::make_shared<imagehead::Head>();
    std::string error;
    if (!imagehead::loadHead(cfg.checkpoint, *head, &error)) {
      headState_.error = error;
      std::cout << "[io-image-head] load FAILED checkpoint=" << cfg.checkpoint
                << " error=" << error << std::endl;
      const bool hasFallback = !cfg.fallbackCheckpoint.empty() &&
                               cfg.fallbackCheckpoint != cfg.checkpoint;
      if (hasFallback) {
        auto fallback = std::make_shared<imagehead::Head>();
        std::string fallbackError;
        if (imagehead::loadHead(cfg.fallbackCheckpoint, *fallback, &fallbackError)) {
          head_ = std::move(fallback);
          headState_.loaded = true;
          headState_.fallbackUsed = true;
          headState_.fallbackError = error;
          headState_.loadedCheckpoint = cfg.fallbackCheckpoint;
          headState_.error.clear();
          headState_.type = head_->type;
          headState_.inDim = head_->inDim;
          headState_.outDim = head_->outDim;
          headState_.hidden = head_->hidden;
          headState_.dropout = head_->dropout;
          headState_.normalize = head_->normalize;
          headState_.weightBytes = std::to_string(head_->weightBytes);
          headState_.weightSha256 = head_->weightSha256;
          std::cout << "[io-image-head] fallback loaded type=" << head_->type
                    << " in=" << head_->inDim << " out=" << head_->outDim
                    << " hidden=" << head_->hidden
                    << " bytes=" << head_->weightBytes
                    << " sha256=" << head_->weightSha256
                    << " checkpoint=" << cfg.fallbackCheckpoint << std::endl;
          return;
        }
        headState_.fallbackError = error + "; fallback failed: " + fallbackError;
        std::cout << "[io-image-head] fallback FAILED checkpoint="
                  << cfg.fallbackCheckpoint << " error=" << fallbackError
                  << std::endl;
      }
      std::cout << "[io-image-head] -> "
                << (cfg.require ? "fail-closed" : "fail-open (baseline)")
                << std::endl;
      return;
    }
    head_ = std::move(head);
    headState_.loaded = true;
    headState_.loadedCheckpoint = cfg.checkpoint;
    headState_.type = head_->type;
    headState_.inDim = head_->inDim;
    headState_.outDim = head_->outDim;
    headState_.hidden = head_->hidden;
    headState_.dropout = head_->dropout;
    headState_.normalize = head_->normalize;
    headState_.weightBytes = std::to_string(head_->weightBytes);
    headState_.weightSha256 = head_->weightSha256;
    std::cout << "[io-image-head] loaded type=" << head_->type
              << " in=" << head_->inDim
              << " out=" << head_->outDim
              << " hidden=" << head_->hidden
              << " normalize=" << (head_->normalize ? "1" : "0")
              << " bytes=" << head_->weightBytes
              << " sha256=" << head_->weightSha256
              << " variant=" << cfg_.id
              << " checkpoint=" << cfg.checkpoint << std::endl;
  }

  void loadManifest(const std::string &kind, std::string &inputName, std::string &outputName,
                    std::vector<int> &inputShape, std::vector<int> &outputShape, int &conceptDim) {
    std::error_code ec;
    const std::string &path = (kind == "encoder") ? modelPath_ : decoderPath_;
    if (path.empty()) return;
    auto dir = std::filesystem::path(path).parent_path();
    auto manifest = readModelManifest(dir);
    if (!manifest.is_object()) return;
    inputName = manifest.value("input_name", kind == "encoder" ? "pixel_values" : "concept");
    outputName = manifest.value("output_name", kind == "encoder" ? "concept" : "reconstruction");
    if (manifest.contains("input_shape") && manifest["input_shape"].is_array())
      inputShape = manifest["input_shape"].get<std::vector<int>>();
    if (manifest.contains("output_shape") && manifest["output_shape"].is_array())
      outputShape = manifest["output_shape"].get<std::vector<int>>();
    if (manifest.contains("concept_dim") && manifest["concept_dim"].is_number())
      conceptDim = manifest["concept_dim"].get<int>();
    if (inputShape.empty())
      inputShape = (kind == "encoder") ? std::vector<int>{1, 3, kDefaultResolution, kDefaultResolution}
                                         : std::vector<int>{1, conceptDim, 1, 1};
    if (outputShape.empty())
      outputShape = (kind == "encoder") ? std::vector<int>{1, conceptDim, 1, 1}
                                         : std::vector<int>{1, 3, kDefaultResolution, kDefaultResolution};
  }

  std::vector<float> prepareImageInput(const std::vector<uint8_t> &imageBytes,
                                       int width,
                                       int height,
                                       const std::string &mimeType) {
    cv::Mat img;
    if (!imageBytes.empty() && width > 0 && height > 0 &&
        static_cast<int>(imageBytes.size()) == width * height * 3) {
      img = cv::Mat(height, width, CV_8UC3, const_cast<uint8_t *>(imageBytes.data()));
    } else if (!imageBytes.empty()) {
      std::vector<int> params;
      const std::vector<uint8_t> *source = &imageBytes;
      std::vector<uint8_t> tmp;
      if (!mimeType.empty() && mimeType.find("/raw") != std::string::npos &&
          width > 0 && height > 0 && static_cast<int>(imageBytes.size()) >= width * height * 3) {
        img = cv::Mat(height, width, CV_8UC3, const_cast<uint8_t *>(imageBytes.data()));
      } else {
        cv::Mat decoded = cv::imdecode(imageBytes, cv::IMREAD_COLOR);
        if (!decoded.empty()) img = decoded;
      }
    }

    if (img.empty()) {
      int targetRes = cfg_.resolution > 0 ? cfg_.resolution : kDefaultResolution;
      if (width > 0 && height > 0) {
        img = cv::Mat::zeros(height, width, CV_8UC3);
      } else {
        img = cv::Mat::zeros(targetRes, targetRes, CV_8UC3);
      }
    }

    const int res = cfg_.resolution > 0 ? cfg_.resolution : kDefaultResolution;
    if (cfg_.imagenetEvalCrop) {
      /* timm/ImageNet eval policy — identical to tools/resnet_head_adapter.py
         `_load_image_224` (crop_pct 0.95, Pillow BICUBIC, center crop) that
         produced the measured image-adapter protocol numbers.  Uses the
         Pillow-exact resampler above (not cv::INTER_CUBIC) so the adapter sees
         the same pixels as the protocol reference.  Variant-gated: the legacy
         encoder keeps the historical direct-resize policy below so its outputs
         stay bit-identical. */
      constexpr double kCropPct = 0.95;
      const double scale =
          static_cast<double>(res) / kCropPct /
          static_cast<double>(std::max(1, std::min(img.cols, img.rows)));
      const int newW = std::max(res, static_cast<int>(std::llround(img.cols * scale)));
      const int newH = std::max(res, static_cast<int>(std::llround(img.rows * scale)));
      if (newW != img.cols || newH != img.rows) {
        cv::Mat resized = pilBicubicResize(img, newW, newH);
        if (!resized.empty()) {
          img = resized;
        } else {
          cv::resize(img, img, cv::Size(newW, newH), 0, 0, cv::INTER_CUBIC);
        }
      }
      const int left = (img.cols - res) / 2;
      const int top = (img.rows - res) / 2;
      img = img(cv::Rect(left, top, res, res)).clone();
    } else if (img.rows != res || img.cols != res) {
      // Legacy policy: direct resize, INTER_LINEAR (unchanged behaviour).
      cv::resize(img, img, cv::Size(res, res), 0, 0, cv::INTER_LINEAR);
    }

    // BGR -> RGB
    cv::cvtColor(img, img, cv::COLOR_BGR2RGB);

    cv::Mat floatImg;
    img.convertTo(floatImg, CV_32FC3, 1.0 / 255.0);

    // ImageNet normalization by default
    constexpr float kMean[3] = {0.485f, 0.456f, 0.406f};
    constexpr float kStd[3] = {0.229f, 0.224f, 0.225f};
    for (int y = 0; y < floatImg.rows; ++y) {
      auto *row = floatImg.ptr<cv::Vec3f>(y);
      for (int x = 0; x < floatImg.cols; ++x) {
        for (int c = 0; c < 3; ++c) {
          row[x][c] = (row[x][c] - kMean[c]) / kStd[c];
        }
      }
    }

    std::vector<float> input(static_cast<size_t>(res * res * 3));
    for (int c = 0; c < 3; ++c) {
      for (int y = 0; y < res; ++y) {
        const auto *row = floatImg.ptr<cv::Vec3f>(y);
        for (int x = 0; x < res; ++x) {
          input[static_cast<size_t>(c * res * res + y * res + x)] = row[x][c];
        }
      }
    }
    return input;
  }

  std::vector<uint8_t> renderImage(const std::vector<float> &output,
                                   const std::string &mimeType) {
    const int res = cfg_.resolution > 0 ? cfg_.resolution : kDefaultResolution;
    const size_t expected = static_cast<size_t>(res * res * 3);
    if (output.size() < expected) {
      lastError_ = "ONNX image decoder output size mismatch";
      return {};
    }

    cv::Mat img(res, res, CV_32FC3);
    for (int c = 0; c < 3; ++c) {
      for (int y = 0; y < res; ++y) {
        auto *row = img.ptr<cv::Vec3f>(y);
        for (int x = 0; x < res; ++x) {
          row[x][c] = output[static_cast<size_t>(c * res * res + y * res + x)];
        }
      }
    }

    // Assume decoder outputs roughly [-1, 1] or [0, 1] normalized logits.
    // Robust linear map: find min/max, stretch to [0, 255] while preserving shape.
    double minVal = 0, maxVal = 0;
    cv::minMaxLoc(img.reshape(1), &minVal, &maxVal);
    double range = maxVal - minVal;
    if (range < 1e-6) range = 1.0;
    cv::Mat scaled;
    cv::Mat((img - minVal) * (255.0 / range)).convertTo(scaled, CV_8UC3);

    cv::Mat bgr;
    cv::cvtColor(scaled, bgr, cv::COLOR_RGB2BGR);

    std::vector<int> compressParams;
    std::string ext = ".png";
    if (mimeType == "image/jpeg" || mimeType == "image/jpg") {
      ext = ".jpg";
      compressParams = {cv::IMWRITE_JPEG_QUALITY, 90};
    }
    std::vector<uint8_t> out;
    if (!cv::imencode(ext, bgr, out, compressParams)) {
      lastError_ = "local ONNX image decoder: cv::imencode failed";
      return {};
    }
    lastError_.clear();
    return out;
  }

  VideoModelConfig cfg_;
  int targetDim_;
  bool gpu_;
  bool gpuRequested_ = false;
  std::string requested_ = "cpu";
  GpuDecision gpuDecision_;
  std::string fallbackReason_;
  std::string modelPath_;
  std::string decoderPath_;
  size_t samples_ = 0;
  mutable std::string lastError_;
  std::string encoderInputName_;
  std::string encoderOutputName_;
  std::vector<int> encoderInputShape_;
  std::vector<int> encoderOutputShape_;
  std::string decoderInputName_;
  std::string decoderOutputName_;
  std::vector<int> decoderInputShape_;
  std::vector<int> decoderOutputShape_;
  int conceptDim_ = 0;
  /* 2026-11-22 io-image-head (flag io.imageHead.enabled, default false). */
  std::shared_ptr<imagehead::Head> head_;
  imagehead::RuntimeState headState_;
};

class VideoHbdnnModel : public VideoModel {
 public:
  VideoHbdnnModel(VideoModelConfig cfg, int targetDim,
                  std::string requested = "bpu")
      : cfg_(std::move(cfg)), targetDim_(targetDim > 0 ? targetDim : kDefaultConceptDim),
        requested_(std::move(requested)),
        modelPath_(resolveBpuModelPath(phoenix::resolveConfig<std::string>("jepa.image.horizonModel", "", "JEPA_IMAGE_HORIZON_MODEL"), "encoder", imageWeightsDir(cfg_.id))),
        decoderPath_(resolveBpuModelPath(phoenix::resolveConfig<std::string>("jepa.image.horizonDecoderModel", "", "JEPA_IMAGE_HORIZON_DECODER_MODEL"), "decoder", imageWeightsDir(cfg_.id))) {
    if (modelPath_.empty()) {
      lastError_ = "local BPU image encoder model (model_encoder.bin) is not configured";
    } else if (!rdk_x5_bpu::available()) {
      lastError_ = "RDK X5 hbDNN runtime is unavailable";
    }
  }

  std::vector<float> encode(const std::vector<uint8_t> &, int, int, const std::string &) override {
    if (modelPath_.empty()) {
      lastError_ = "local BPU image encoder model (model_encoder.bin) is not configured";
      return {};
    }
    if (!rdk_x5_bpu::available()) {
      lastError_ = "RDK X5 hbDNN runtime is unavailable";
      return {};
    }
    lastError_ = "BPU image encoder preprocessing is not implemented in this build";
    return {};
  }

  std::vector<float> encodeContext(const std::vector<uint8_t> &imageBytes,
                                   int width,
                                   int height,
                                   const std::string &mimeType,
                                   const std::vector<bool> &) override {
    return encode(imageBytes, width, height, mimeType);
  }

  std::vector<float> encodeTarget(const std::vector<uint8_t> &imageBytes,
                                  int width,
                                  int height,
                                  const std::string &mimeType,
                                  const std::vector<int> &) override {
    return encode(imageBytes, width, height, mimeType);
  }

  std::vector<float> predictTarget(const std::vector<float> &contextRepr, const std::vector<int> &) override { return contextRepr; }

  float adapt(const std::vector<uint8_t> &, int, int, const std::string &, int, float) override {
    lastError_ = "BPU image model does not support in-process adaptation";
    return -1.0f;
  }

  std::vector<uint8_t> decode(const std::vector<float> &, const std::string &) override {
    if (decoderPath_.empty()) {
      lastError_ = "local BPU image decoder model (model_decoder.bin) is not configured";
      return {};
    }
    if (!rdk_x5_bpu::available()) {
      lastError_ = "RDK X5 hbDNN runtime is unavailable";
      return {};
    }
    lastError_ = "BPU image decoder rendering is not implemented in this build";
    return {};
  }

  nlohmann::json status() const override {
    std::error_code ec;
    bool modelReady = !modelPath_.empty() && std::filesystem::is_regular_file(modelPath_, ec);
    bool decoderReady = !decoderPath_.empty() && std::filesystem::is_regular_file(decoderPath_, ec);
    bool bpuReady = rdk_x5_bpu::available();
    std::string backend = kind_.empty() ? std::string("horizon-hbdnn") : kind_;
    if (!bpuReady || !modelReady) backend += "-unavailable";
    const bool artifactReady = kind_ == "video-decoder" ? decoderReady : modelReady;
    const ReadinessContract readiness = evaluateReadiness(
        requested_, "bpu", "hbdnn", artifactReady, bpuReady,
        bpuReady ? std::string()
                 : std::string("bpu-runtime-unavailable: RDK X5 hbDNN "
                               "runtime/compiled .bin not present"));
    nlohmann::json j = {{"id", cfg_.id}, {"arch", cfg_.arch},
                        {"backend", backend},
                        {"resolution", cfg_.resolution},
                        {"targetDim", targetDim_},
                        {"samples", samples_},
                        {"modelPath", modelPath_},
                        {"decoderPath", decoderPath_},
                        {"decoderReady", decoderReady && bpuReady},
                        {"error", lastError_}};
    applyReadinessContract(j, readiness);
    return j;
  }

  const VideoModelConfig &config() const override { return cfg_; }

 private:
  VideoModelConfig cfg_;
  int targetDim_;
  std::string requested_ = "bpu";
  std::string modelPath_;
  std::string decoderPath_;
  size_t samples_ = 0;
  mutable std::string lastError_;
};

static bool bpuModelAvailable(const std::string &variantId) {
  using phoenix::deployment::LocalBackendType;
  std::error_code ec;
  if (!rdk_x5_bpu::available()) return false;
  // Compiled BPU models are stored in the legacy ijepa tree; newer end-to-end
  // .bin exports may land in additive_jepa.  Accept either.
  auto ijepaDir = std::filesystem::path("runtime_store") / "models" / "ijepa" / variantId;
  auto additiveBpuDir = std::filesystem::path("runtime_store") / "models" / "additive_jepa" / variantId;
  return std::filesystem::is_regular_file(ijepaDir / "best.bin", ec) ||
         std::filesystem::is_regular_file(ijepaDir / "model_encoder.bin", ec) ||
         std::filesystem::is_regular_file(ijepaDir / "model_decoder.bin", ec) ||
         std::filesystem::is_regular_file(additiveBpuDir / "best.bin", ec) ||
         std::filesystem::is_regular_file(additiveBpuDir / "model_encoder.bin", ec) ||
         std::filesystem::is_regular_file(additiveBpuDir / "model_decoder.bin", ec);
}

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

std::unique_ptr<VideoModel> createVideoModel(
    const std::string &variantId, int targetDim, const std::string & /*backend*/) {
  const auto *v = findVideoModelVariant(variantId);
  if (!v) {
    VideoModelConfig unknownCfg;
    unknownCfg.id = variantId;
    unknownCfg.arch = "unknown";
    return std::make_unique<VideoUnavailableModel>(
        unknownCfg, targetDim, "unknown image variant: " + variantId);
  }

  const auto &deployment = phoenix::deployment::ModelDeploymentConfig::instance().vision();
  /* The declared backend is part of the readiness contract: a bpu/gpu request
     that executes on CPU must be reported (requested=bpu/gpu, selected=cpu,
     fallbackUsed=true, reason=...) instead of being forgotten by the fallback
     object. */
  const std::string requested =
      phoenix::deployment::localBackendTypeToString(deployment.localBackend);

  if (deployment.placement == phoenix::deployment::ModelPlacement::ServerClient) {
    return std::make_unique<VideoServerClientModel>(*v, targetDim);
  }

  if (deployment.placement == phoenix::deployment::ModelPlacement::Remote) {
    if (deployment.remote.url.empty()) {
      return std::make_unique<VideoUnavailableModel>(
          *v, targetDim, "remote image placement configured but remote.url is empty",
          "remote");
    }
    return std::make_unique<VideoRemoteModel>(*v, targetDim, deployment.remote);
  }

  auto backend = chooseLocalBackend(imageWeightsDir(v->id), deployment);
  if (backend == phoenix::deployment::LocalBackendType::Bpu) {
#if PHOENIX_EDGE_IMAGE_ENABLED
    auto hbdnn = std::make_unique<VideoHbdnnModel>(*v, targetDim, requested);
    if (hbdnn->status().value("artifactReady", false) &&
        hbdnn->status().value("runtimeReady", false)) {
      return hbdnn;
    }
#endif
    // Graceful fallback: if the BPU runtime or compiled .bin is unavailable,
    // use the local ONNX model so the deployment is still feasible.  `requested`
    // is passed through, so status reports the fallback honestly.
    std::error_code ec;
    auto additiveDir = std::filesystem::path("runtime_store") / "models" / "additive_jepa" / imageWeightsDir(v->id);
    if (std::filesystem::is_regular_file(additiveDir / "best.onnx", ec)) {
      return std::make_unique<VideoLocalOnnxModel>(*v, targetDim, false, requested);
    }
    return std::make_unique<VideoUnavailableModel>(
        *v, targetDim,
        "local BPU image backend is unavailable and no ONNX fallback found",
        requested);
  }

  if (backend == phoenix::deployment::LocalBackendType::Cpu ||
      backend == phoenix::deployment::LocalBackendType::Gpu) {
    bool gpu = backend == phoenix::deployment::LocalBackendType::Gpu;
    return std::make_unique<VideoLocalOnnxModel>(*v, targetDim, gpu, requested);
  }

  if (backend == phoenix::deployment::LocalBackendType::Js) {
    return std::make_unique<VideoFallbackModel>(*v, targetDim, requested);
  }

  // Auto-detected nothing: use fallback so the bridge still returns a clear error.
  return std::make_unique<VideoFallbackModel>(*v, targetDim, requested);
}

std::unique_ptr<VideoEncoder> createVideoEncoder(
    const std::string &variantId, int targetDim, const std::string &backend) {
  auto model = createVideoModel(variantId, targetDim, backend);
  if (model) model->kind_ = "video-encoder";
  return model;
}

std::unique_ptr<VideoDecoder> createVideoDecoder(
    const std::string &variantId, int targetDim, const std::string &backend) {
  auto model = createVideoModel(variantId, targetDim, backend);
  if (model) model->kind_ = "video-decoder";
  return model;
}

namespace {

constexpr const char *kShippedImageEncoderVariant = "video-encoder";

/* Classify WHY `variant` cannot be used, in operator-facing terms:
   unknown-variant-registry | onnx-missing:<detail> | status-not-ready:<detail>.
   Returns an empty string when the variant is usable. */
std::string imageEncoderUnavailableReason(const std::string &variant) {
  if (findVideoModelVariant(variant) == nullptr) {
    return "unknown-variant-registry";
  }
  auto probe = createVideoModel(variant, 0, "auto");
  if (!probe) return "status-not-ready:model creation failed";
  const nlohmann::json status = probe->status();
  /* Selection must not depend on the readiness POLICY: with
     io.readiness.requireDeclaredBackend=true a bpu/gpu fallback reports
     ready=false, but the shipped CPU ONNX model is still usable. */
  if (status.value("artifactReady", false) && status.value("runtimeReady", true)) {
    return {};
  }
  std::string detail = status.value("error", std::string());
  if (detail.empty()) detail = "model not ready";
  const bool looksMissing =
      detail.find("missing") != std::string::npos ||
      detail.find("not configured") != std::string::npos;
  return std::string(looksMissing ? "onnx-missing: " : "status-not-ready: ") +
         detail;
}

void logImageEncoderSelected(const ImageEncoderChoice &choice) {
  const nlohmann::json status =
      choice.model ? choice.model->status() : nlohmann::json::object();
  std::cout << "[io-head] image encoder variant=" << choice.variant
            << " conceptDim=" << status.value("conceptDim", 0)
            << " targetDim=" << status.value("targetDim", 0)
            << " backend=" << status.value("backend", std::string("unknown"))
            << std::endl;
}

}  // namespace

ImageEncoderChoice createImageEncoderWithFallback(
    const std::string &requestedVariant, int targetDim,
    const std::string &backend) {
  ImageEncoderChoice choice;
  choice.requestedVariant = requestedVariant;
  choice.variant = requestedVariant.empty()
                       ? std::string(kShippedImageEncoderVariant)
                       : requestedVariant;

  if (choice.variant != kShippedImageEncoderVariant) {
    const std::string reason = imageEncoderUnavailableReason(choice.variant);
    if (reason.empty()) {
      choice.model = createVideoModel(choice.variant, targetDim, backend);
      if (choice.model) {
        logImageEncoderSelected(choice);
        return choice;
      }
    }
    choice.fellBack = true;
    choice.reason = reason.empty() ? "status-not-ready:model creation failed"
                                   : reason;
    std::cout << "[io-head] image encoder fallback requested=" << choice.variant
              << " reason=" << choice.reason
              << " selected=" << kShippedImageEncoderVariant << std::endl;
    choice.variant = kShippedImageEncoderVariant;
  }

  choice.model = createVideoModel(choice.variant, targetDim, backend);
  logImageEncoderSelected(choice);
  return choice;
}

}  // namespace io
}  // namespace phoenix
