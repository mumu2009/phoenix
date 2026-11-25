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

   v10.1 MLP branch (doc/v10.1/image_head_mlp_loader.md): type="mlp" is the
   two-layer head  y = W2 @ relu(W1 @ x + b1) + b2  with W1 (hidden x inDim),
   W2 (outDim x hidden), plus b1 (hidden) and b2 (outDim).  The contract fields
   type/hidden/dropout/activation/layers are honoured: activation must be
   "relu", dropout is validated (inference only: it is NOT applied, matching
   torch's eval mode) and `layers` when present must be the canonical
   [linear W1, relu, linear W2] sequence whose shapes agree with inDim/outDim/
   hidden.  The shipped MLP artifact is a numpy .npz (ZIP of .npy entries,
   stored/uncompressed); the loader reads W1/b1/W2/b2 from it directly, so the
   checkpoint file and its recorded sha256 are consumed unchanged.  The same
   normalize flag then applies l2-normalisation to the head output.
   An inconsistent MLP file never loads partially: it returns false and the
   seam falls back to the linear checkpoint (io.imageHead.fallbackCheckpoint).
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
  /* Known-good linear checkpoint used when `checkpoint` (usually the MLP)
     cannot be loaded consistently.  Empty disables the fallback. */
  std::string fallbackCheckpoint{kDefaultCheckpoint};
  bool require{false};     /* true: fail closed when the head cannot load */
  std::string variants{"video-encoder"}; /* comma/space list, "*" = any */
};

inline Config loadConfig() {
  Config c;
  c.enabled = phoenix::resolveConfig<bool>("io.imageHead.enabled", false,
                                           "AI_IMAGE_HEAD_ENABLED");
  /* v10.1 MLP loader: io.imageHead.checkpoint is the canonical key.  The
     pre-existing jepa.image.headCheckpoint key is still honoured (same env
     var), so a linear deployment that set it keeps its exact behaviour. */
  c.checkpoint = phoenix::resolveConfig<std::string>(
      "io.imageHead.checkpoint", std::string(), "AI_IMAGE_HEAD_CHECKPOINT");
  if (c.checkpoint.empty()) {
    c.checkpoint = phoenix::resolveConfig<std::string>(
        "jepa.image.headCheckpoint", std::string(kDefaultCheckpoint),
        "AI_IMAGE_HEAD_CHECKPOINT");
  }
  c.fallbackCheckpoint = phoenix::resolveConfig<std::string>(
      "io.imageHead.fallbackCheckpoint", std::string(kDefaultCheckpoint),
      "AI_IMAGE_HEAD_FALLBACK_CHECKPOINT");
  c.require = phoenix::resolveConfig<bool>("io.imageHead.require", false,
                                           "AI_IMAGE_HEAD_REQUIRE");
  c.variants = phoenix::resolveConfig<std::string>(
      "io.imageHead.variants", std::string("video-encoder"),
      "AI_IMAGE_HEAD_VARIANTS");
  return c;
}

/* A loaded head (immutable after load()).
   type=="linear": w (outDim x inDim row-major) + bias (outDim).
   type=="mlp"   : w1 (hidden x inDim), b1 (hidden), w2 (outDim x hidden),
                   b2 (outDim); dropout is validated but never applied. */
struct Head {
  bool loaded{false};
  std::string error;
  std::string contractPath;
  std::string weightFile;    /* resolved path */
  std::string weightSha256;  /* contract-recorded; audit only */
  std::string type{"linear"};
  std::string activation{"none"};
  std::size_t inDim{0};
  std::size_t outDim{0};
  std::size_t hidden{0};
  double dropout{0.0};
  bool normalize{true};
  std::size_t weightBytes{0};
  std::vector<float> w;   /* outDim x inDim, row-major (linear) */
  std::vector<float> bias; /* outDim (linear) */
  std::vector<float> w1;  /* hidden x inDim, row-major (mlp) */
  std::vector<float> b1;  /* hidden (mlp) */
  std::vector<float> w2;  /* outDim x hidden, row-major (mlp) */
  std::vector<float> b2;  /* outDim (mlp) */
};

/* Apply y = W x + b (linear) or y = W2 relu(W1 x + b1) + b2 (mlp).
   Wrong-width input or an incomplete head returns {} (never garbage).  The
   linear arithmetic below is the pre-v10.1 code unchanged (double
   accumulation, one float32 store per output), so linear checkpoints keep
   byte-identical outputs. */
inline std::vector<float> apply(const Head &h, const std::vector<float> &x) {
  std::vector<float> y;
  if (!h.loaded || h.inDim == 0 || h.outDim == 0) return y;
  if (x.size() != h.inDim) return y;
  if (h.type == "mlp") {
    if (h.hidden == 0 || h.w1.size() != h.hidden * h.inDim ||
        h.b1.size() != h.hidden || h.w2.size() != h.outDim * h.hidden ||
        h.b2.size() != h.outDim)
      return y;
    std::vector<float> hiddenUnit(h.hidden);
    for (std::size_t j = 0; j < h.hidden; ++j) {
      const float *row = h.w1.data() + j * h.inDim;
      double acc = static_cast<double>(h.b1[j]);
      for (std::size_t i = 0; i < h.inDim; ++i)
        acc += static_cast<double>(row[i]) * static_cast<double>(x[i]);
      hiddenUnit[j] = acc > 0.0 ? static_cast<float>(acc) : 0.0f;
    }
    y.resize(h.outDim);
    for (std::size_t o = 0; o < h.outDim; ++o) {
      const float *row = h.w2.data() + o * h.hidden;
      double acc = static_cast<double>(h.b2[o]);
      for (std::size_t j = 0; j < h.hidden; ++j)
        acc += static_cast<double>(row[j]) * static_cast<double>(hiddenUnit[j]);
      y[o] = static_cast<float>(acc);
    }
    return y;
  }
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

/* ---- minimal numpy .npz / .npy reader (v10.1 MLP head) -------------------
   The MLP checkpoints are written by numpy.savez: a ZIP archive whose entries
   are STORED (method 0) .npy files.  Reading them in-process avoids exporting
   a second artifact and keeps the recorded checkpoint sha256 meaningful.  Only
   what the head needs is supported: little-endian float32 arrays, C order,
   stored entries.  Anything else fails with an operator-facing error. */
inline std::uint16_t readU16le(const std::uint8_t *p) {
  return static_cast<std::uint16_t>(p[0]) |
         static_cast<std::uint16_t>(static_cast<std::uint16_t>(p[1]) << 8);
}
inline std::uint32_t readU32le(const std::uint8_t *p) {
  return static_cast<std::uint32_t>(p[0]) |
         (static_cast<std::uint32_t>(p[1]) << 8) |
         (static_cast<std::uint32_t>(p[2]) << 16) |
         (static_cast<std::uint32_t>(p[3]) << 24);
}

inline bool parseNpyFloat32(const std::uint8_t *data, std::size_t size,
                            std::vector<long long> &shape,
                            std::vector<float> &values, std::string *error) {
  auto fail = [&](const std::string &why) {
    if (error) *error = "invalid .npy array: " + why;
    return false;
  };
  if (size < 10) return fail("file is shorter than a .npy header");
  if (data[0] != 0x93 || std::memcmp(data + 1, "NUMPY", 5) != 0)
    return fail("bad magic");
  const std::uint8_t major = data[6];
  std::size_t headerLen = 0, headerOff = 0;
  if (major == 1) {
    headerLen = readU16le(data + 8);
    headerOff = 10;
  } else if (major == 2 || major == 3) {
    if (size < 12) return fail("truncated version-2 header");
    headerLen = readU32le(data + 8);
    headerOff = 12;
  } else {
    return fail("unsupported .npy version " + std::to_string(major));
  }
  if (headerOff + headerLen > size) return fail("header length out of range");
  const std::string header(reinterpret_cast<const char *>(data + headerOff),
                           headerLen);
  if (header.find("True") != std::string::npos &&
      header.find("'fortran_order': True") != std::string::npos)
    return fail("Fortran-order arrays are not supported");
  if (header.find("'<f4'") == std::string::npos &&
      header.find("\"<f4\"") == std::string::npos)
    return fail("only little-endian float32 arrays are supported");
  const std::size_t shapeKey = header.find("'shape'");
  if (shapeKey == std::string::npos) return fail("no shape");
  const std::size_t lparen = header.find('(', shapeKey);
  const std::size_t rparen = lparen == std::string::npos
                                 ? std::string::npos
                                 : header.find(')', lparen);
  if (lparen == std::string::npos || rparen == std::string::npos)
    return fail("unparseable shape");
  shape.clear();
  for (std::size_t i = lparen + 1; i < rparen;) {
    while (i < rparen && (header[i] == ' ' || header[i] == ',' || header[i] == '\t')) ++i;
    if (i >= rparen) break;
    if (header[i] < '0' || header[i] > '9') return fail("non-integral shape");
    long long dim = 0;
    while (i < rparen && header[i] >= '0' && header[i] <= '9') {
      dim = dim * 10 + (header[i] - '0');
      ++i;
    }
    shape.push_back(dim);
  }
  std::size_t count = 1;
  for (long long d : shape) {
    if (d < 0 || d > (1LL << 31)) return fail("shape dimension out of range");
    if (d != 0 && count > (static_cast<std::size_t>(1) << 31) /
                              static_cast<std::size_t>(d))
      return fail("array is too large");
    count *= static_cast<std::size_t>(d);
  }
  const std::size_t payload = size - headerOff - headerLen;
  if (payload != count * sizeof(float))
    return fail("payload " + std::to_string(payload) + " B != expected " +
                std::to_string(count * sizeof(float)) + " B");
  values.resize(count);
  if (count) std::memcpy(values.data(), data + headerOff + headerLen,
                         count * sizeof(float));
  for (float v : values) {
    if (!std::isfinite(v)) return fail("non-finite value");
  }
  return true;
}

/* Find one STORED entry in the .npz ZIP (local file headers, sequential). */
inline bool findNpzEntry(const std::vector<std::uint8_t> &zip,
                         const std::string &name, const std::uint8_t *&out,
                         std::size_t &outSize, std::string *error) {
  auto fail = [&](const std::string &why) {
    if (error) *error = "invalid .npz head file: " + why;
    return false;
  };
  std::size_t p = 0;
  while (p + 30 <= zip.size()) {
    if (readU32le(zip.data() + p) != 0x04034b50u) break;
    const std::uint16_t flags = readU16le(zip.data() + p + 6);
    const std::uint16_t method = readU16le(zip.data() + p + 8);
    const std::uint32_t csize = readU32le(zip.data() + p + 18);
    const std::uint32_t usize = readU32le(zip.data() + p + 22);
    const std::uint16_t nameLen = readU16le(zip.data() + p + 26);
    const std::uint16_t extraLen = readU16le(zip.data() + p + 28);
    if (p + 30 + nameLen + extraLen > zip.size())
      return fail("truncated local header");
    const std::string fileName(reinterpret_cast<const char *>(zip.data() + p + 30),
                               nameLen);
    if (flags & 0x0008u) return fail("data-descriptor entries are unsupported");
    if (method != 0)
      return fail("entry " + fileName + " is compressed (only stored npz is supported)");
    if (csize != usize) return fail("entry " + fileName + " has mismatched sizes");
    const std::size_t dataOff = p + 30 + nameLen + extraLen;
    if (dataOff + csize > zip.size()) return fail("entry " + fileName + " is truncated");
    if (fileName == name + ".npy") {
      out = zip.data() + dataOff;
      outSize = csize;
      return true;
    }
    p = dataOff + csize;
  }
  return fail("entry " + name + ".npy not found");
}

inline bool loadNpzFloat32(const std::vector<std::uint8_t> &zip,
                           const std::string &name,
                           std::vector<long long> &shape,
                           std::vector<float> &values, std::string *error) {
  const std::uint8_t *data = nullptr;
  std::size_t size = 0;
  if (!findNpzEntry(zip, name, data, size, error)) return false;
  return parseNpyFloat32(data, size, shape, values, error);
}

inline bool shapeIs(const std::vector<long long> &shape,
                    std::initializer_list<long long> want) {
  if (shape.size() != want.size()) return false;
  std::size_t i = 0;
  for (long long d : want) {
    if (shape[i++] != d) return false;
  }
  return true;
}

inline std::string lowerAscii(std::string s) {
  for (char &c : s)
    c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  return s;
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
  if (head.type != "linear" && head.type != "mlp")
    return fail("unsupported head type: " + head.type);
  if (head.type == "linear") {
    const std::string activation = contract.value("activation", std::string("none"));
    if (activation != "none")
      return fail("unsupported head activation: " + activation);
    head.activation = activation;
  }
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

  /* ---- v10.1 MLP head: type="mlp" -> y = W2 relu(W1 x + b1) + b2 ----------
     Contract fields honoured: type, inDim/outDim, hidden, dropout,
     activation ("relu"), normalize and layers.  Weight tensors come from the
     shipped numpy .npz (W1, b1, W2, b2); a malformed file never loads. */
  if (head.type == "mlp") {
    head.activation = detail::lowerAscii(
        contract.value("activation", std::string("relu")));
    if (head.activation != "relu")
      return fail("mlp head activation is not relu: " + head.activation);
    if (!contract.contains("hidden") || !contract["hidden"].is_number_integer())
      return fail("mlp head contract must carry integer hidden");
    const long long hidden = contract["hidden"].get<long long>();
    if (hidden <= 0 || hidden > 65536)
      return fail("mlp head hidden dim is out of range");
    head.hidden = static_cast<std::size_t>(hidden);
    if (contract.contains("dropout")) {
      if (!contract["dropout"].is_number())
        return fail("mlp head dropout is not a number");
      head.dropout = contract["dropout"].get<double>();
      if (!std::isfinite(head.dropout) || head.dropout < 0.0 || head.dropout >= 1.0)
        return fail("mlp head dropout is out of range [0,1)");
    }
    /* layers: the canonical [linear W1, relu, linear W2] sequence. */
    if (contract.contains("layers")) {
      if (!contract["layers"].is_array() || contract["layers"].size() != 3)
        return fail("mlp head layers must be [linear, relu, linear]");
      const auto &layers = contract["layers"];
      auto checkLinear = [&](const nlohmann::json &layer, const std::string &wantName,
                             long long rows, long long cols) -> std::string {
        if (!layer.is_object()) return "mlp layer is not an object";
        const std::string lt = layer.value("type", std::string());
        if (lt != "linear") return "mlp layer type is not linear: " + lt;
        const std::string nm = layer.value("name", std::string());
        if (!nm.empty() && nm != wantName)
          return "mlp layer name " + nm + " != " + wantName;
        if (layer.contains("shape")) {
          if (!layer["shape"].is_array() || layer["shape"].size() != 2)
            return "mlp " + wantName + " shape is not 2-D";
          if (!layer["shape"][0].is_number_integer() ||
              !layer["shape"][1].is_number_integer())
            return "mlp " + wantName + " shape is not integral";
          if (layer["shape"][0].get<long long>() != rows ||
              layer["shape"][1].get<long long>() != cols)
            return "mlp " + wantName + " shape does not match hidden x inDim";
        }
        return std::string();
      };
      std::string layerError = checkLinear(layers[0], "W1", hidden, inDim);
      if (layerError.empty()) {
        const nlohmann::json &relu = layers[1];
        if (!relu.is_object() || relu.value("type", std::string()) != "relu")
          layerError = "mlp layers[1] is not relu";
      }
      if (layerError.empty()) layerError = checkLinear(layers[2], "W2", outDim, hidden);
      if (!layerError.empty()) return fail(layerError);
    }
    /* Optional top-level tensor shapes (same convention as the linear head). */
    if (contract.contains("tensors")) {
      if (!contract["tensors"].is_array())
        return fail("head contract tensors is not an array");
      for (const auto &t : contract["tensors"]) {
        if (!t.is_object() || !t.contains("name") || !t["name"].is_string()) continue;
        const std::string name = t["name"].get<std::string>();
        if (!t.contains("shape") || !t["shape"].is_array()) continue;
        std::vector<long long> shape;
        for (const auto &d : t["shape"]) {
          if (!d.is_number_integer())
            return fail("head contract tensor shape is not integral");
          shape.push_back(d.get<long long>());
        }
        bool ok = true;
        if (name == "W1") ok = detail::shapeIs(shape, {hidden, inDim});
        else if (name == "b1") ok = detail::shapeIs(shape, {hidden});
        else if (name == "W2") ok = detail::shapeIs(shape, {outDim, hidden});
        else if (name == "b2") ok = detail::shapeIs(shape, {outDim});
        if (!ok) return fail("head contract " + name + " shape does not match the MLP dims");
      }
    }
    std::vector<std::uint8_t> bytes;
    std::string readError;
    if (!detail::readFileBytes(head.weightFile, bytes, &readError))
      return fail(readError);
    if (contract.contains("weightBytes") &&
        contract["weightBytes"].is_number_integer() &&
        contract["weightBytes"].get<long long>() !=
            static_cast<long long>(bytes.size()))
      return fail("head weight byte count disagrees with contract weightBytes");
    head.weightBytes = bytes.size();
    std::vector<long long> s1, sb1, s2, sb2;
    if (!detail::loadNpzFloat32(bytes, "W1", s1, head.w1, &readError))
      return fail(readError);
    if (!detail::loadNpzFloat32(bytes, "b1", sb1, head.b1, &readError))
      return fail(readError);
    if (!detail::loadNpzFloat32(bytes, "W2", s2, head.w2, &readError))
      return fail(readError);
    if (!detail::loadNpzFloat32(bytes, "b2", sb2, head.b2, &readError))
      return fail(readError);
    if (!detail::shapeIs(s1, {hidden, inDim}) ||
        !detail::shapeIs(sb1, {hidden}) ||
        !detail::shapeIs(s2, {outDim, hidden}) ||
        !detail::shapeIs(sb2, {outDim}))
      return fail("mlp weight tensor shapes do not match hidden/inDim/outDim");
    head.loaded = true;
    head.error.clear();
    if (error) error->clear();
    return true;
  }

  /* ---- linear head (pre-v10.1 behaviour, unchanged) ---------------------- */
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
  std::string checkpoint;         /* configured checkpoint */
  std::string loadedCheckpoint;   /* checkpoint actually loaded (fallback aware) */
  std::string fallbackCheckpoint;
  std::string variants;
  std::string error;
  std::string fallbackError;      /* why the configured checkpoint was rejected */
  bool fallbackUsed{false};
  bool require{false};
  std::string type{"linear"};
  std::size_t inDim{0};
  std::size_t outDim{0};
  std::size_t hidden{0};
  double dropout{0.0};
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
  j["loadedCheckpoint"] = s.loadedCheckpoint;
  j["fallbackCheckpoint"] = s.fallbackCheckpoint;
  j["fallbackUsed"] = s.fallbackUsed;
  j["variants"] = s.variants;
  j["type"] = s.type;
  j["inDim"] = s.inDim;
  j["outDim"] = s.outDim;
  j["hidden"] = s.hidden;
  j["dropout"] = s.dropout;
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
  if (!s.fallbackError.empty()) j["fallbackError"] = s.fallbackError;
  return j;
}

}  // namespace imagehead
}  // namespace io
}  // namespace phoenix
