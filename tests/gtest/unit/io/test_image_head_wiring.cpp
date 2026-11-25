/* test_image_head_wiring.cpp - unit tests for the v10.1 image-head inference seam.

   Covers the pure helpers in io_image_head.hpp only (no ONNX, no gateway):
     * the shipped deploy contract loads (dims / bytes / recorded sha256 / type);
     * apply() reproduces the recorded float32 reference values for a fixed input;
     * wrong-width input never produces a partial row;
     * the flag defaults OFF and the variant gate is exact-token, case-insensitive;
     * l2Normalize()/fingerprint() are well-behaved;
     * truncated weights / alien contract format / non-image modality fail open
       with an operator-facing error instead of loading garbage;
     * statusJson() carries the applied/skipped counters and the last output stats.
*/
#include <gtest/gtest.h>

#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include <vector>

#include "io_image_head.hpp"

namespace ih = phoenix::io::imagehead;
namespace fs = std::filesystem;

namespace {

constexpr const char *kDeployContract =
    "runtime_store/models/io_train2/20261117_2330/image/"
    "head_a_linear128_deploy.contract.json";
constexpr const char *kDeploySha256 =
    "3216baa2200cadfaef4087d62a68e842ddac4b358d9d9afde7f00934289afb2e";
/* v10.1 MLP head (doc/v10.1/image_head_training_v2.md §7.1). */
constexpr const char *kMlpContract =
    "runtime_store/models/io_head/20261126_v2/"
    "head_mlp1024_ce_d0.2_b512.contract.json";
constexpr const char *kMlpSha256 =
    "cb111792f2a423f8476d5a4f97e5cbec8c117b5195867984ff55861722c1094a";
constexpr std::size_t kMlpFileBytes = 1055162;

/* Deterministic exactly-representable input: x[i] = (i%17 - 8) / 8. */
std::vector<float> fixedInput() {
  std::vector<float> x(128);
  for (int i = 0; i < 128; ++i) x[static_cast<std::size_t>(i)] = static_cast<float>((i % 17) - 8) / 8.0f;
  return x;
}

class TempDir {
 public:
  explicit TempDir(const std::string &tag) {
    static std::atomic<unsigned long long> counter{0};
    path_ = fs::temp_directory_path() /
            ("phx_io_image_head_" + tag + "_" +
             std::to_string(counter.fetch_add(1)));
    std::error_code ec;
    fs::remove_all(path_, ec);
    fs::create_directories(path_, ec);
  }
  ~TempDir() {
    std::error_code ec;
    fs::remove_all(path_, ec);
  }
  const fs::path &path() const { return path_; }

 private:
  fs::path path_;
};

void writeText(const fs::path &p, const std::string &text) {
  std::ofstream out(p, std::ios::binary | std::ios::trunc);
  out.write(text.data(), static_cast<std::streamsize>(text.size()));
}

void writeBytes(const fs::path &p, const std::vector<std::uint8_t> &bytes) {
  std::ofstream out(p, std::ios::binary | std::ios::trunc);
  out.write(reinterpret_cast<const char *>(bytes.data()),
            static_cast<std::streamsize>(bytes.size()));
}

}  // namespace

TEST(ImageHeadContract, LoadsDeployCheckpointFromDisk) {
  ih::Head head;
  std::string error;
  ASSERT_TRUE(ih::loadHead(kDeployContract, head, &error)) << error;
  EXPECT_TRUE(head.loaded);
  EXPECT_TRUE(head.error.empty());
  EXPECT_EQ(head.type, "linear");
  EXPECT_EQ(head.inDim, 128u);
  EXPECT_EQ(head.outDim, 128u);
  EXPECT_TRUE(head.normalize);
  EXPECT_EQ(head.weightBytes, 66048u);
  EXPECT_EQ(head.weightSha256, kDeploySha256);
  ASSERT_EQ(head.w.size(), 128u * 128u);
  ASSERT_EQ(head.bias.size(), 128u);
  /* The shipped head is initialised from identity and trained: not identity. */
  double offDiagonal = 0.0;
  for (std::size_t o = 0; o < 128; ++o) {
    for (std::size_t i = 0; i < 128; ++i) {
      if (o == i) continue;
      offDiagonal += std::fabs(static_cast<double>(head.w[o * 128 + i]));
    }
  }
  EXPECT_GT(offDiagonal, 1.0);
}

TEST(ImageHeadApply, MatchesRecordedFloat32Reference) {
  ih::Head head;
  std::string error;
  ASSERT_TRUE(ih::loadHead(kDeployContract, head, &error)) << error;
  const std::vector<float> x = fixedInput();
  const std::vector<float> y = ih::apply(head, x);
  ASSERT_EQ(y.size(), 128u);
  /* Reference produced with numpy from the same .f32 weights:
     y = W @ x + b (float64 accumulation, rounded to float32). */
  const double expectedFirst8[8] = {
      -2.1686787605285645, -1.649616003036499,  -2.1398892402648926,
      -0.6903265714645386, 1.1387830972671509,  -3.1556246280670166,
      -0.1150282472372055, 2.12965726852417};
  for (int i = 0; i < 8; ++i) {
    EXPECT_NEAR(static_cast<double>(y[static_cast<std::size_t>(i)]), expectedFirst8[i], 1e-6)
        << "head output component " << i;
  }
  const std::vector<float> unit = ih::l2Normalize(y);
  ASSERT_EQ(unit.size(), 128u);
  EXPECT_NEAR(static_cast<double>(unit[0]), -0.10951924999900306, 1e-6);
  EXPECT_NEAR(static_cast<double>(unit[1]), -0.0833063479603949, 1e-6);
  const double norm = std::sqrt(ih::dot(y, y));
  EXPECT_NEAR(norm, 19.80180434533934, 1e-4);
  /* cosine to the (normalised) raw input, the quantity the status reports */
  const std::vector<float> rawUnit = ih::l2Normalize(x);
  EXPECT_NEAR(ih::dot(unit, rawUnit), 0.4912210108625228, 1e-6);
}

TEST(ImageHeadApply, WrongWidthReturnsEmptyInsteadOfPartialRow) {
  ih::Head head;
  std::string error;
  ASSERT_TRUE(ih::loadHead(kDeployContract, head, &error)) << error;
  EXPECT_TRUE(ih::apply(head, std::vector<float>(127, 0.1f)).empty());
  EXPECT_TRUE(ih::apply(head, std::vector<float>(129, 0.1f)).empty());
  ih::Head unloaded;
  EXPECT_TRUE(ih::apply(unloaded, fixedInput()).empty());
}

TEST(ImageHeadGate, ConfigDefaultsKeepTheSeamOff) {
  const ih::Config defaults{};
  EXPECT_FALSE(defaults.enabled);
  EXPECT_FALSE(defaults.require);
  EXPECT_EQ(defaults.checkpoint, ih::kDefaultCheckpoint);
  EXPECT_EQ(defaults.fallbackCheckpoint, ih::kDefaultCheckpoint);
  EXPECT_EQ(defaults.variants, "video-encoder");
}

TEST(ImageHeadGate, VariantListIsExactTokenCaseInsensitive) {
  ih::Config cfg;
  cfg.variants = "video-encoder, vision_resnet18_a1_in1k_adapter";
  EXPECT_TRUE(ih::variantAllowed(cfg, "video-encoder"));
  EXPECT_TRUE(ih::variantAllowed(cfg, "VIDEO-ENCODER"));
  EXPECT_TRUE(ih::variantAllowed(cfg, " vision_resnet18_a1_in1k_adapter "));
  EXPECT_FALSE(ih::variantAllowed(cfg, "vision_resnet50_a1_in1k_adapter"));
  EXPECT_FALSE(ih::variantAllowed(cfg, "video-encode"));
  cfg.variants = "*";
  EXPECT_TRUE(ih::variantAllowed(cfg, "anything"));
  cfg.variants = "";
  EXPECT_FALSE(ih::variantAllowed(cfg, "video-encoder"));
}

TEST(ImageHeadHelpers, NormalizeAndFingerprint) {
  std::vector<float> v{3.0f, 4.0f};
  const std::vector<float> n = ih::l2Normalize(v);
  EXPECT_NEAR(n[0], 0.6, 1e-6);
  EXPECT_NEAR(n[1], 0.8, 1e-6);
  EXPECT_NEAR(ih::dot(n, n), 1.0, 1e-6);
  const std::vector<float> zero(4, 0.0f);
  EXPECT_EQ(ih::l2Normalize(zero), zero);  /* never amplified */
  EXPECT_NE(ih::fingerprint(v), ih::fingerprint(n));
  EXPECT_EQ(ih::fingerprint(v), ih::fingerprint(v));
}

TEST(ImageHeadContract, RejectsTruncatedWeights) {
  TempDir tmp("truncated");
  writeBytes(tmp.path() / "w.f32", std::vector<std::uint8_t>(100, 0));
  nlohmann::json contract{{"format", ih::kFormat}, {"modality", "image"},
                          {"type", "linear"}, {"inDim", 128}, {"outDim", 128},
                          {"normalize", true}, {"weightFile", "w.f32"}};
  writeText(tmp.path() / "head.contract.json", contract.dump(2));
  ih::Head head;
  std::string error;
  EXPECT_FALSE(ih::loadHead((tmp.path() / "head.contract.json").string(), head, &error));
  EXPECT_FALSE(head.loaded);
  EXPECT_NE(error.find("byte count"), std::string::npos) << error;
}

TEST(ImageHeadContract, RejectsAlienFormatAndModality) {
  TempDir tmp("alien");
  writeBytes(tmp.path() / "w.f32", std::vector<std::uint8_t>(66048, 0));
  nlohmann::json contract{{"format", "someone.else.v9"}, {"modality", "image"},
                          {"type", "linear"}, {"inDim", 128}, {"outDim", 128},
                          {"weightFile", "w.f32"}};
  {
    writeText(tmp.path() / "a.json", contract.dump(2));
    ih::Head head;
    std::string error;
    EXPECT_FALSE(ih::loadHead((tmp.path() / "a.json").string(), head, &error));
    EXPECT_NE(error.find("unsupported head contract format"), std::string::npos) << error;
  }
  contract["format"] = ih::kFormat;
  contract["modality"] = "audio";
  {
    writeText(tmp.path() / "b.json", contract.dump(2));
    ih::Head head;
    std::string error;
    EXPECT_FALSE(ih::loadHead((tmp.path() / "b.json").string(), head, &error));
    EXPECT_NE(error.find("modality is not image"), std::string::npos) << error;
  }
  contract["modality"] = "image";
  contract["tensors"] = nlohmann::json::array(
      {nlohmann::json{{"name", "W"}, {"shape", {128, 64}}},
       nlohmann::json{{"name", "b"}, {"shape", {128}}}});
  {
    writeText(tmp.path() / "c.json", contract.dump(2));
    ih::Head head;
    std::string error;
    EXPECT_FALSE(ih::loadHead((tmp.path() / "c.json").string(), head, &error));
    EXPECT_NE(error.find("W shape"), std::string::npos) << error;
  }
}

TEST(ImageHeadStatus, JsonCarriesCountersAndLastOutputStats) {
  ih::RuntimeState state;
  state.enabled = true;
  state.loaded = true;
  state.variantAllowed = true;
  state.checkpoint = ih::kDefaultCheckpoint;
  state.variants = "video-encoder";
  state.inDim = 128;
  state.outDim = 128;
  state.weightBytes = "66048";
  state.weightSha256 = kDeploySha256;
  state.applied.store(3);
  state.skipped.store(1);
  state.lastBaselineNorm.store(21.5);
  state.lastOutputNorm.store(19.8018);
  state.lastCosineToBaseline.store(0.491221);
  state.lastOutputHash.store(0xDEADBEEFULL);
  const nlohmann::json j = ih::statusJson(state);
  EXPECT_TRUE(j["enabled"].get<bool>());
  EXPECT_TRUE(j["loaded"].get<bool>());
  EXPECT_EQ(j["applied"].get<std::size_t>(), 3u);
  EXPECT_EQ(j["skipped"].get<std::size_t>(), 1u);
  EXPECT_EQ(j["inDim"].get<int>(), 128);
  EXPECT_EQ(j["weightBytes"].get<std::string>(), "66048");
  EXPECT_EQ(j["weightSha256"].get<std::string>(), kDeploySha256);
  EXPECT_EQ(j["lastOutputHash"].get<std::string>(), std::to_string(0xDEADBEEFULL));
  EXPECT_DOUBLE_EQ(j["lastCosineToBaseline"].get<double>(), 0.491221);
  EXPECT_EQ(j["type"].get<std::string>(), "linear");
  EXPECT_FALSE(j["fallbackUsed"].get<bool>());
  EXPECT_FALSE(j.contains("error"));
  state.error = "head contract not found: nope";
  EXPECT_EQ(ih::statusJson(state)["error"].get<std::string>(), "head contract not found: nope");
}

/* ------------------------------------------------------------------------
   v10.1 MLP loader (type="mlp", numpy .npz checkpoint).
   ------------------------------------------------------------------------ */

TEST(ImageHeadMlpContract, LoadsShippedCheckpointFromDisk) {
  ih::Head head;
  std::string error;
  ASSERT_TRUE(ih::loadHead(kMlpContract, head, &error)) << error;
  EXPECT_TRUE(head.loaded);
  EXPECT_EQ(head.type, "mlp");
  EXPECT_EQ(head.activation, "relu");
  EXPECT_EQ(head.inDim, 128u);
  EXPECT_EQ(head.outDim, 128u);
  EXPECT_EQ(head.hidden, 1024u);
  EXPECT_DOUBLE_EQ(head.dropout, 0.2);
  EXPECT_TRUE(head.normalize);
  EXPECT_EQ(head.weightBytes, kMlpFileBytes);
  EXPECT_EQ(head.weightSha256, kMlpSha256);
  /* The .npz is read in-process: W1 1024x128, b1 1024, W2 128x1024, b2 128. */
  ASSERT_EQ(head.w1.size(), 1024u * 128u);
  ASSERT_EQ(head.b1.size(), 1024u);
  ASSERT_EQ(head.w2.size(), 128u * 1024u);
  ASSERT_EQ(head.b2.size(), 128u);
  EXPECT_TRUE(head.w.empty());
  EXPECT_TRUE(head.bias.empty());
}

TEST(ImageHeadMlpApply, MatchesNumpyReference) {
  ih::Head head;
  std::string error;
  ASSERT_TRUE(ih::loadHead(kMlpContract, head, &error)) << error;
  const std::vector<float> x = fixedInput();
  const std::vector<float> y = ih::apply(head, x);
  ASSERT_EQ(y.size(), 128u);
  /* Reference: numpy float32 y = relu(x @ W1.T + b1) @ W2.T + b2 on the same
     .npz tensors (the C++ accumulates in float64; measured max |diff| before
     normalisation ~1.2e-6 on this input). */
  const double expectedUnit[8] = {
      0.03885621950030327,  0.001537130563519895, -0.0372956320643425,
      -0.2192118763923645,  -0.135607048869133,   0.05516764521598816,
      -0.13214190304279327, 0.10819058120250702};
  const std::vector<float> unit = ih::l2Normalize(y);
  for (int i = 0; i < 8; ++i) {
    EXPECT_NEAR(static_cast<double>(unit[static_cast<std::size_t>(i)]),
                expectedUnit[i], 1e-6)
        << "mlp unit output component " << i;
  }
  EXPECT_NEAR(std::sqrt(ih::dot(y, y)), 22.034103393554688, 1e-4);
  const std::vector<float> rawUnit = ih::l2Normalize(x);
  EXPECT_NEAR(ih::dot(unit, rawUnit), 0.051672838628292084, 1e-6);
  /* relu is real: a linear head cannot reproduce this output. */
  EXPECT_NE(ih::fingerprint(y), ih::fingerprint(x));
}

TEST(ImageHeadMlpApply, ReloadIsDeterministic) {
  ih::Head first;
  ih::Head second;
  std::string error;
  ASSERT_TRUE(ih::loadHead(kMlpContract, first, &error)) << error;
  ASSERT_TRUE(ih::loadHead(kMlpContract, second, &error)) << error;
  const std::vector<float> a = ih::apply(first, fixedInput());
  const std::vector<float> b = ih::apply(second, fixedInput());
  ASSERT_EQ(a.size(), b.size());
  ASSERT_FALSE(a.empty());
  EXPECT_EQ(std::memcmp(a.data(), b.data(), a.size() * sizeof(float)), 0);
}

TEST(ImageHeadMlpContract, RejectsInconsistentDimsAndLayers) {
  nlohmann::json base;
  {
    std::ifstream in(kMlpContract);
    ASSERT_TRUE(in.good());
    in >> base;
  }
  TempDir tmp("mlp_bad");
  /* Absolute weightFile so every mutant contract reads the real .npz. */
  base["weightFile"] =
      (fs::absolute(fs::path(kMlpContract)).parent_path() /
       "head_mlp1024_ce_d0.2_b512.npz").string();
  auto reject = [&](nlohmann::json contract, const std::string &needle) {
    writeText(tmp.path() / "c.json", contract.dump(2));
    ih::Head head;
    std::string error;
    EXPECT_FALSE(ih::loadHead((tmp.path() / "c.json").string(), head, &error));
    EXPECT_FALSE(head.loaded);
    EXPECT_NE(error.find(needle), std::string::npos) << error;
  };
  {
    auto c = base;
    c["hidden"] = 512;
    reject(c, "shape");
  }
  {
    auto c = base;
    c["layers"][1]["type"] = "tanh";
    reject(c, "not relu");
  }
  {
    auto c = base;
    c["layers"][2]["shape"] = {128, 512};
    reject(c, "shape");
  }
  {
    auto c = base;
    c["activation"] = "gelu";
    reject(c, "activation");
  }
  {
    auto c = base;
    c["dropout"] = 1.0;
    reject(c, "dropout");
  }
  {
    auto c = base;
    c["tensors"] = nlohmann::json::array(
        {nlohmann::json{{"name", "W1"}, {"shape", {1024, 64}}}});
    reject(c, "W1 shape");
  }
}

TEST(ImageHeadMlpContract, RejectsTruncatedNpzWithoutLoadingPartially) {
  TempDir tmp("mlp_truncated");
  std::vector<std::uint8_t> full;
  {
    std::ifstream in((fs::absolute(fs::path(kMlpContract)).parent_path() /
                      "head_mlp1024_ce_d0.2_b512.npz").string(),
                     std::ios::binary);
    ASSERT_TRUE(in.good());
    full.assign(std::istreambuf_iterator<char>(in),
                std::istreambuf_iterator<char>());
  }
  ASSERT_GT(full.size(), 1024u);
  full.resize(1024);
  writeBytes(tmp.path() / "head.npz", full);
  nlohmann::json contract{{"format", ih::kFormat}, {"modality", "image"},
                          {"type", "mlp"}, {"inDim", 128}, {"outDim", 128},
                          {"hidden", 1024}, {"dropout", 0.2},
                          {"activation", "relu"}, {"normalize", true},
                          {"weightFile", "head.npz"}};
  writeText(tmp.path() / "head.contract.json", contract.dump(2));
  ih::Head head;
  std::string error;
  EXPECT_FALSE(ih::loadHead((tmp.path() / "head.contract.json").string(), head,
                            &error));
  EXPECT_FALSE(head.loaded);
  EXPECT_FALSE(error.empty());
}
