/* io_image_head.hpp - v10.1 image-head inference seam (default OFF).

   The trained image head (doc/v10.1/io_training.md §4-§7, re-trained and
   re-packaged by tools/io_scaleup.py -> runtime_store/models/io_train2/
   20261117_2330/image/head_a_linear128_deploy.{f32,contract.json}) is a single
   linear layer 128 -> 128 applied to the FROZEN in-house vision encoder output
   BEFORE normalisation:

       baseline concept = normalize( encoder(x) )
       head     concept = normalize( W @ encoder(x) + b )

   Where it is consumed (the seam): VideoLocalOnnxModel::encode() in
   video_model.cpp, after the ONNX output is read and dimension-checked and
   before projectToDimension()/normalizeVector().  Everything downstream
   consumes that one vector, so the head output reaches:

     1. MixedModalConceptBridge::encode() -> SemanticUnit.semanticVector
        (external_mixed_modal_io.cpp image/video branch), hence
        ConceptMatrix::addOrUpdate() prototypes/residuals;
     2. GatewayServer::semanticUnitToUnitQuery() (main_hub_parts/
        116_section_tail.inc) -> inference::UnitQueryIO.rows, i.e. the image
        unit row that inference_unit_pipeline.hpp feeds to /phx/generate;
     3. frontend_server.cpp /vision/analyze `embedding` + world-model evidence.

   Read-out (the measurable part): cosine k-NN top-1 / top-5 and a closed-form
   ridge probe on the io_training held-out split, exactly as
   tools/io_train_head.py does it (doc/v10.1/io_training.md §5.1, §9).

   Flag: io.imageHead.enabled (default false) / AI_IMAGE_HEAD_ENABLED.
   With the flag off, NOTHING here is loaded and encode() is byte-identical to
   the legacy path.  With it on but a missing/invalid contract the path fails
   OPEN (baseline concept, one [io-head] log line) unless
   io.imageHead.require=true, which fails CLOSED (encode error).

   The head applies only to the encoder variant it was trained on
   (io.imageHead.variants, default "video-encoder"; "*" = any).  It is
   deliberately NOT applied to the ResNet50 adapter variant: that encoder has
   its own 2048->128 adapter and the recorded 3-seed protocol shows the
   128->128 head on top of it LOSES accuracy (0.5082 vs 0.5637 top-1,
   runtime_store/models/additive_jepa/vision_resnet50_a1_in1k_adapter/
   contract.json "adapter_ce_existing_head").

   Contract format (phoenix.io_head.v1, written by tools/io_scaleup.py):
     {"format","modality","type":"linear","inDim","outDim","normalize",
      "activation":"none","weightFile","weightDtype":"float32-le",
      "weightOrder":"rowmajor","tensors":[{"name":"W","shape":[outDim,inDim]},
      {"name":"b","shape":[outDim]}],"weightBytes","weightSha256",...}
   weightFile is raw little-endian float32, W row-major then b.  weightSha256
   is recorded for audit only (same convention as audio_env_decomposer.hpp);
   the loader enforces dims, tensor shapes, finite values and the byte count.
*/
#pragma once

#include <atomic>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <memory>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "phoenix_config.hpp"

namespace phoenix {
namespace io {
namespace imagehead {

inline constexpr const char *kFormat = "phoenix.io_head.v1";
/* The checkpoint the io_train2 round packaged for a C++ loader. */
inline constexpr const char *kDefaultCheckpoint =
    "runtime_store/models/io_train2/20261117_2330/image/"
    "head_a_linear128_deploy.contract.json";

/* Flag/knob snapshot.  Resolved once per model construction (not hot-reloaded),
   matching the io_decomp/audioEnv convention. */
struct Config {
  bool enabled{false};
  std::string checkpoint{kDefaultCheckpoint};
  bool require{false};     /* true: fail closed when the head cannot load */
  std::string variants{"video-encoder"}; /* comma/space list, "*" = any */
};

inline Config loadConfig() {
  Config c;
  c.enabled = phoenix::resolveConfig<bool>("io.imageHead.enabled", false,
                                           "AI_IMAGE_HEAD_ENABLED");
  c.checkpoint = phoenix::resolveConfig<std::string>(
      "jepa.image.headCheckpoint", std::string(kDefaultCheckpoint),
      "AI_IMAGE_HEAD_CHECKPOINT");
  c.require = phoenix::resolveConfig<bool>("io.imageHead.require", false,
                                           "AI_IMAGE_HEAD_REQUIRE");
  c.variants = phoenix::resolveConfig<std::string>(
      "io.imageHead.variants", std::string("video-encoder"),
      "AI_IMAGE_HEAD_VARIANTS");
  return c;
}

/* A loaded 128->128 linear head (immutable after load()). */
struct Head {
  bool loaded{false};
  std::string error;
  std::string contractPath;
  std::string weightFile;    /* resolved path */
  std::string weightSha256;  /* contract-recorded; audit only */
  std::string type{"linear"};
  std::size_t inDim{0};
  std::size_t outDim{0};
  bool normalize{true};
  std::size_t weightBytes{0};
  std::vector<float> w;   /* outDim x inDim, row-major */
  std::vector<float> bias; /* outDim */
};

/* Apply y = W x + b.  Wrong-width input returns {} (never garbage). */
inline std::vector<float> apply(const Head &h, const std::vector<float> &x) {
  std::vector<float> y;
  if (!h.loaded || h.inDim == 0 || h.outDim == 0) return y;
  if (x.size() != h.inDim) return y;
  y.resize(h.outDim);
  for (std::size_t o = 0; o < h.outDim; ++o) {
    const float *row = h.w.data() + o * h.inDim;
    double acc = static_cast<double>(h.bias[o]);
    for (std::size_t i = 0; i < h.inDim; ++i)
      acc += static_cast<double>(row[i]) * static_cast<double>(x[i]);
    y[o] = static_cast<float>(acc);
  }
  return y;
}

inline std::vector<float> l2Normalize(std::vector<float> v) {
  double s = 0.0;
  for (float x : v) s += static_cast<double>(x) * static_cast<double>(x);
  const double n = std::sqrt(s);
  if (n <= 1e-12) return v;
  const float f = static_cast<float>(1.0 / n);
  for (float &x : v) x *= f;
  return v;
}

inline double dot(const std::vector<float> &a, const std::vector<float> &b) {
  if (a.size() != b.size()) return 0.0;
  double s = 0.0;
  for (std::size_t i = 0; i < a.size(); ++i)
    s += static_cast<double>(a[i]) * static_cast<double>(b[i]);
  return s;
}

/* Variant gate: is `variant` listed in cfg.variants?  Exact token, trimmed,
   case-insensitive. */
inline bool variantAllowed(const Config &cfg, const std::string &variant) {
  std::string list;
  list.reserve(cfg.variants.size());
  for (char c : cfg.variants) list.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(c))));
  std::string v;
  v.reserve(variant.size());
  for (char c : variant) v.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(c))));
  const auto trim = [](std::string s) {
    const char *ws = " \t\r\n";
    const std::size_t a = s.find_first_not_of(ws);
    if (a == std::string::npos) return std::string();
    const std::size_t b = s.find_last_not_of(ws);
    return s.substr(a, b - a + 1);
  };
  v = trim(v);
  std::size_t i = 0;
  while (i < list.size()) {
    while (i < list.size() && (list[i] == ',' || list[i] == ' ' || list[i] == ';' || list[i] == '\t')) ++i;
    std::size_t j = i;
    while (j < list.size() && list[j] != ',' && list[j] != ' ' && list[j] != ';' && list[j] != '\t') ++j;
    const std::string token = list.substr(i, j - i);
    if (token == "*" || (!token.empty() && token == v)) return true;
    i = j;
  }
  return false;
}

namespace detail {

inline bool readFileBytes(const std::string &path, std::vector<std::uint8_t> &out,
                          std::string *error) {
  std::error_code ec;
  if (!std::filesystem::is_regular_file(path, ec)) {
    if (error) *error = "head weight file not found: " + path;
    return false;
  }
  std::ifstream in(path, std::ios::binary);
  if (!in) {
    if (error) *error = "head weight file unreadable: " + path;
    return false;
  }
  in.seekg(0, std::ios::end);
  const std::streamoff size = in.tellg();
  in.seekg(0, std::ios::beg);
  if (size < 0) {
    if (error) *error = "head weight file has no size: " + path;
    return false;
  }
  out.resize(static_cast<std::size_t>(size));
  if (!out.empty()) in.read(reinterpret_cast<char *>(out.data()), size);
  if (!in && !out.empty()) {
    if (error) *error = "head weight file short read: " + path;
    return false;
  }
  return true;
}

}  // namespace detail

/* Load a phoenix.io_head.v1 contract + its raw float32 weight file.
   Never throws; on failure returns false, head.loaded stays false and *error
   (when given) carries the operator-facing reason.  `path` may be relative to
   the process cwd (the runtime resolves model paths the same way). */
inline bool loadHead(const std::string &contractPath, Head &head,
                     std::string *error) {
  head = Head{};
  head.contractPath = contractPath;
  auto fail = [&](const std::string &why) {
    head.loaded = false;
    head.error = why;
    if (error) *error = why;
    return false;
  };
  std::error_code ec;
  if (!std::filesystem::is_regular_file(contractPath, ec))
    return fail("head contract not found: " + contractPath);
  nlohmann::json contract;
  try {
    std::ifstream in(contractPath);
    if (!in) return fail("head contract unreadable: " + contractPath);
    in >> contract;
  } catch (const std::exception &e) {
    return fail(std::string("head contract is not valid JSON: ") + e.what());
  }
  if (!contract.is_object()) return fail("head contract is not a JSON object");
  const std::string format = contract.value("format", std::string());
  if (!format.empty() && format != kFormat)
    return fail("unsupported head contract format: " + format);
  const std::string modality = contract.value("modality", std::string("image"));
  if (modality != "image")
    return fail("head contract modality is not image: " + modality);
  head.type = contract.value("type", std::string("linear"));
  if (head.type != "linear")
    return fail("unsupported head type: " + head.type);
  const std::string activation = contract.value("activation", std::string("none"));
  if (activation != "none")
    return fail("unsupported head activation: " + activation);
  if (!contract.contains("inDim") || !contract["inDim"].is_number_integer() ||
      !contract.contains("outDim") || !contract["outDim"].is_number_integer())
    return fail("head contract must carry integer inDim/outDim");
  const long long inDim = contract["inDim"].get<long long>();
  const long long outDim = contract["outDim"].get<long long>();
  if (inDim <= 0 || outDim <= 0 || inDim > 65536 || outDim > 65536)
    return fail("head contract dims out of range");
  head.inDim = static_cast<std::size_t>(inDim);
  head.outDim = static_cast<std::size_t>(outDim);
  head.normalize = contract.value("normalize", true);
  head.weightSha256 = contract.value("weightSha256", std::string());
  const std::string weightFile = contract.value("weightFile", std::string());
  if (weightFile.empty()) return fail("head contract has no weightFile");
  const std::filesystem::path base = std::filesystem::path(contractPath).parent_path();
  const std::filesystem::path resolved =
      std::filesystem::path(weightFile).is_absolute() ? std::filesystem::path(weightFile)
                                                      : base / weightFile;
  head.weightFile = resolved.string();

  /* Tensor shapes are optional but enforced when present. */
  if (contract.contains("tensors")) {
    if (!contract["tensors"].is_array()) return fail("head contract tensors is not an array");
    for (const auto &t : contract["tensors"]) {
      if (!t.is_object() || !t.contains("name") || !t["name"].is_string()) continue;
      const std::string name = t["name"].get<std::string>();
      if (!t.contains("shape") || !t["shape"].is_array()) continue;
      std::vector<long long> shape;
      for (const auto &d : t["shape"]) {
        if (!d.is_number_integer()) return fail("head contract tensor shape is not integral");
        shape.push_back(d.get<long long>());
      }
      if (name == "W") {
        if (shape.size() != 2 || shape[0] != static_cast<long long>(head.outDim) ||
            shape[1] != static_cast<long long>(head.inDim))
          return fail("head contract W shape does not match outDim x inDim");
      } else if (name == "b") {
        if (shape.size() != 1 || shape[0] != static_cast<long long>(head.outDim))
          return fail("head contract b shape does not match outDim");
      }
    }
  }

  std::vector<std::uint8_t> bytes;
  std::string readError;
  if (!detail::readFileBytes(head.weightFile, bytes, &readError)) return fail(readError);
  const std::size_t wCount = head.outDim * head.inDim;
  const std::size_t bCount = head.outDim;
  const std::size_t need = (wCount + bCount) * sizeof(float);
  if (bytes.size() != need)
    return fail("head weight byte count " + std::to_string(bytes.size()) +
                " != expected " + std::to_string(need));
  if (contract.contains("weightBytes") && contract["weightBytes"].is_number_integer() &&
      contract["weightBytes"].get<long long>() != static_cast<long long>(bytes.size()))
    return fail("head weight byte count disagrees with contract weightBytes");
  head.weightBytes = bytes.size();
  head.w.resize(wCount);
  head.bias.resize(bCount);
  std::memcpy(head.w.data(), bytes.data(), wCount * sizeof(float));
  std::memcpy(head.bias.data(), bytes.data() + wCount * sizeof(float), bCount * sizeof(float));
  for (std::size_t i = 0; i < wCount; ++i) {
    if (!std::isfinite(head.w[i])) return fail("head W has a non-finite weight");
  }
  for (std::size_t i = 0; i < bCount; ++i) {
    if (!std::isfinite(head.bias[i])) return fail("head b has a non-finite weight");
  }
  head.loaded = true;
  head.error.clear();
  if (error) error->clear();
  return true;
}

/* Runtime state of one model instance, exposed through status()/the
   /vision/analyze response so an isolated run can prove the head is active. */
struct RuntimeState {
  bool enabled{false};
  bool loaded{false};
  bool variantAllowed{false};
  std::string checkpoint;
  std::string variants;
  std::string error;
  bool require{false};
  std::size_t inDim{0};
  std::size_t outDim{0};
  bool normalize{true};
  std::string weightBytes;
  std::string weightSha256;
  std::atomic<std::size_t> applied{0};
  std::atomic<std::size_t> skipped{0};
  std::atomic<double> lastBaselineNorm{0.0};
  std::atomic<double> lastOutputNorm{0.0};
  std::atomic<double> lastCosineToBaseline{0.0};
  std::atomic<std::uint64_t> lastOutputHash{0};
};

/* FNV-1a 64 over the head output bytes: a cheap "outputs present" fingerprint
   (no SHA needed; the weight provenance stays the contract's sha256). */
inline std::uint64_t fingerprint(const std::vector<float> &v) {
  std::uint64_t h = 1469598103934665603ULL;
  const auto *p = reinterpret_cast<const unsigned char *>(v.data());
  const std::size_t n = v.size() * sizeof(float);
  for (std::size_t i = 0; i < n; ++i) {
    h ^= static_cast<std::uint64_t>(p[i]);
    h *= 1099511628211ULL;
  }
  return h;
}

inline nlohmann::json statusJson(const RuntimeState &s) {
  nlohmann::json j;
  j["enabled"] = s.enabled;
  j["loaded"] = s.loaded;
  j["variantAllowed"] = s.variantAllowed;
  j["require"] = s.require;
  j["checkpoint"] = s.checkpoint;
  j["variants"] = s.variants;
  j["inDim"] = s.inDim;
  j["outDim"] = s.outDim;
  j["normalize"] = s.normalize;
  j["weightBytes"] = s.weightBytes;
  j["weightSha256"] = s.weightSha256;
  j["applied"] = s.applied.load();
  j["skipped"] = s.skipped.load();
  j["lastBaselineNorm"] = s.lastBaselineNorm.load();
  j["lastOutputNorm"] = s.lastOutputNorm.load();
  j["lastCosineToBaseline"] = s.lastCosineToBaseline.load();
  j["lastOutputHash"] = std::to_string(s.lastOutputHash.load());
  if (!s.error.empty()) j["error"] = s.error;
  return j;
}

}  // namespace imagehead
}  // namespace io
}  // namespace phoenix
