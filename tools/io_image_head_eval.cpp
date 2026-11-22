/* io_image_head_eval.cpp - sidecar evaluator for the v10.1 image head.

   This tool is deliberately tiny: it applies the SAME header code the runtime
   uses (io_image_head.hpp) to a raw float32 feature matrix, so the measured
   read-out is produced by the wired implementation, not by a numpy rewrite.

   Modes:
     --contract <phoenix.io_head.v1 contract>       required
     --in  <raw little-endian float32 matrix>       rows x inDim
     --out <raw float32 matrix>                     rows x outDim (W x + b)
     --normalize auto|0|1                           default: contract value
     --out-json <path>                              write the report JSON
     --limit <n>                                    first n rows only

   The matrix is row-major, no header: bytes / (4 * inDim) rows.  The companion
   python driver (tools/io_image_head_metrics.py) exports the io_training
   feature caches, calls this tool, and computes the cosine k-NN / ridge probe
   metrics with the exact functions of tools/io_train_head.py.
*/
#include <cmath>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#include "io_image_head.hpp"

namespace ih = phoenix::io::imagehead;

namespace {

bool readBytes(const std::string &path, std::vector<std::uint8_t> &out, std::string *error) {
  std::ifstream in(path, std::ios::binary);
  if (!in) {
    if (error) *error = "cannot open " + path;
    return false;
  }
  in.seekg(0, std::ios::end);
  const std::streamoff size = in.tellg();
  in.seekg(0, std::ios::beg);
  if (size < 0) {
    if (error) *error = "no size for " + path;
    return false;
  }
  out.resize(static_cast<std::size_t>(size));
  if (!out.empty()) in.read(reinterpret_cast<char *>(out.data()), size);
  if (!out.empty() && !in) {
    if (error) *error = "short read " + path;
    return false;
  }
  return true;
}

bool writeBytes(const std::string &path, const std::vector<std::uint8_t> &bytes) {
  std::ofstream out(path, std::ios::binary | std::ios::trunc);
  if (!out) return false;
  if (!bytes.empty()) out.write(reinterpret_cast<const char *>(bytes.data()),
                                static_cast<std::streamsize>(bytes.size()));
  return static_cast<bool>(out);
}

double meanRowNorm(const std::vector<std::vector<float>> &rows) {
  if (rows.empty()) return 0.0;
  double acc = 0.0;
  for (const auto &r : rows) acc += std::sqrt(ih::dot(r, r));
  return acc / static_cast<double>(rows.size());
}

std::string argValue(int argc, char **argv, const std::string &flag, const std::string &fallback = {}) {
  for (int i = 1; i + 1 < argc; ++i) {
    if (flag == argv[i]) return argv[i + 1];
  }
  return fallback;
}

bool hasFlag(int argc, char **argv, const std::string &flag) {
  for (int i = 1; i < argc; ++i) {
    if (flag == argv[i]) return true;
  }
  return false;
}

}  // namespace

int main(int argc, char **argv) {
  if (hasFlag(argc, argv, "--help") || argc < 3) {
    std::cout << "usage: io_image_head_eval --contract <contract> --in <f32> --out <f32> "
                 "[--normalize auto|0|1] [--limit N] [--out-json <path>]\n";
    return argc < 3 ? 2 : 0;
  }
  const std::string contractPath = argValue(argc, argv, "--contract");
  const std::string inPath = argValue(argc, argv, "--in");
  const std::string outPath = argValue(argc, argv, "--out");
  const std::string jsonPath = argValue(argc, argv, "--out-json");
  const std::string normalizeArg = argValue(argc, argv, "--normalize", "auto");
  const std::string limitArg = argValue(argc, argv, "--limit", "0");

  nlohmann::json report;
  report["tool"] = "tools/io_image_head_eval.cpp";
  report["contract"] = contractPath;
  report["input"] = inPath;
  report["output"] = outPath;

  ih::Head head;
  std::string error;
  if (!ih::loadHead(contractPath, head, &error)) {
    report["ok"] = false;
    report["error"] = error;
    std::cout << report.dump(2) << std::endl;
    return 1;
  }
  bool normalize = head.normalize;
  if (normalizeArg == "1" || normalizeArg == "true") normalize = true;
  if (normalizeArg == "0" || normalizeArg == "false") normalize = false;

  std::vector<std::uint8_t> raw;
  if (!readBytes(inPath, raw, &error)) {
    report["ok"] = false;
    report["error"] = error;
    std::cout << report.dump(2) << std::endl;
    return 1;
  }
  const std::size_t rowBytes = head.inDim * sizeof(float);
  if (raw.empty() || raw.size() % rowBytes != 0) {
    report["ok"] = false;
    report["error"] = "input size " + std::to_string(raw.size()) +
                      " is not a multiple of inDim*4 = " + std::to_string(rowBytes);
    std::cout << report.dump(2) << std::endl;
    return 1;
  }
  std::size_t rows = raw.size() / rowBytes;
  if (limitArg != "0") {
    const std::size_t limit = static_cast<std::size_t>(std::stoull(limitArg));
    if (limit > 0 && limit < rows) rows = limit;
  }

  std::vector<std::vector<float>> outRows;
  outRows.reserve(rows);
  std::vector<std::uint8_t> outBytes;
  outBytes.reserve(rows * head.outDim * sizeof(float));
  double minNorm = 1e300, maxNorm = 0.0;
  std::uint64_t firstHash = 0;
  for (std::size_t r = 0; r < rows; ++r) {
    std::vector<float> x(head.inDim);
    std::memcpy(x.data(), raw.data() + r * rowBytes, rowBytes);
    std::vector<float> y = ih::apply(head, x);
    if (y.size() != head.outDim) {
      report["ok"] = false;
      report["error"] = "apply() failed at row " + std::to_string(r);
      std::cout << report.dump(2) << std::endl;
      return 1;
    }
    if (normalize) y = ih::l2Normalize(std::move(y));
    const double n = std::sqrt(ih::dot(y, y));
    if (n < minNorm) minNorm = n;
    if (n > maxNorm) maxNorm = n;
    if (r == 0) firstHash = ih::fingerprint(y);
    outBytes.resize(outBytes.size() + y.size() * sizeof(float));
    std::memcpy(outBytes.data() + outBytes.size() - y.size() * sizeof(float),
                y.data(), y.size() * sizeof(float));
    outRows.push_back(std::move(y));
  }
  if (!writeBytes(outPath, outBytes)) {
    report["ok"] = false;
    report["error"] = "cannot write " + outPath;
    std::cout << report.dump(2) << std::endl;
    return 1;
  }

  report["ok"] = true;
  report["contractFormat"] = ih::kFormat;
  report["type"] = head.type;
  report["inDim"] = head.inDim;
  report["outDim"] = head.outDim;
  report["contractNormalize"] = head.normalize;
  report["appliedNormalize"] = normalize;
  report["weightBytes"] = head.weightBytes;
  report["weightSha256"] = head.weightSha256;
  report["rows"] = rows;
  report["inputBytes"] = raw.size();
  report["outputBytes"] = outBytes.size();
  report["meanOutputNorm"] = meanRowNorm(outRows);
  report["minOutputNorm"] = minNorm;
  report["maxOutputNorm"] = maxNorm;
  report["firstRowFingerprint"] = std::to_string(firstHash);
  if (!jsonPath.empty()) {
    std::ofstream jout(jsonPath, std::ios::trunc);
    if (jout) jout << report.dump(2) << std::endl;
  }
  std::cout << report.dump(2) << std::endl;
  return 0;
}
