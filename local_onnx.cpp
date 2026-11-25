/* local_onnx.cpp - Shared C++->Python one-shot ONNX runner helpers */

#include "local_onnx.hpp"
#include "subprocess.hpp"

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <map>
#include <mutex>
#include <numeric>
#include <sstream>
#include <string>

namespace phoenix {
namespace io {

std::filesystem::path temporaryOnnxPath() {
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
    if (ec) base = ".";
  }
  return base / ("phoenix-onnx-" + std::to_string(sequence.fetch_add(1)));
}

std::string pythonExecutable() {
  std::error_code ec;
  const char *env = std::getenv("PHOENIX_PYTHON");
  if (env && *env) return env;
  const std::vector<std::string> candidates = {
      "Python314/python", "Python314/python.exe", "Python314/pythonw.exe",
      "python3", "python", "py"};
  for (const auto &c : candidates) {
    if (std::filesystem::is_regular_file(c, ec))
      return std::filesystem::absolute(c, ec).string();
  }
  const char *envPath = std::getenv("PATH");
  if (!envPath) return "python3";
  std::string path(envPath);
  std::istringstream iss(path);
  std::string dir;
  while (std::getline(iss, dir, ';')) {
    for (const auto &name : {"python.exe", "python3.exe", "python"}) {
      std::filesystem::path p(dir);
      p /= name;
      if (std::filesystem::is_regular_file(p, ec)) return p.string();
    }
  }
  return "python3";
}

namespace {

/* Run one bounded, side-effect-free python probe.  Never throws; a missing
   interpreter or a stalled child is reported as "not available". */
bool probePython(const std::vector<std::string> &args, std::string *stdoutText) {
  const std::string py = pythonExecutable();
  if (py.empty() || py.find_first_of(" \t") != std::string::npos) return false;
  phoenix::subprocess::RunRequest req;
  req.command = py;
  req.args = args;
  req.timeoutMs = 5000;  // hard bound: a probe must never hang a status() call
  req.maxOutputBytes = 8192;
  const phoenix::subprocess::RunResult r = phoenix::subprocess::run(req);
  if (!r.started || r.timedOut || r.exitCode != 0) return false;
  if (stdoutText) *stdoutText = r.stdoutText;
  return true;
}

}  // namespace

bool onnxRunnerRuntimeAvailable() {
  static const bool available = [] {
    return probePython({"-c", "import onnxruntime"}, nullptr);
  }();
  return available;
}

bool onnxGpuProviderAvailable() {
  static const bool available = [] {
    std::string out;
    if (!probePython({"-c",
                      "import onnxruntime;"
                      "print(','.join(onnxruntime.get_available_providers()))"},
                     &out)) {
      return false;
    }
    return out.find("CUDA") != std::string::npos ||
           out.find("TensorRT") != std::string::npos ||
           out.find("ROCM") != std::string::npos ||
           out.find("Dml") != std::string::npos;
  }();
  return available;
}

namespace {

/* The probe prints exactly one JSON object, but onnxruntime may emit extra
   stdout lines on some builds, so parse the last JSON-looking line. */
nlohmann::json parseLastJsonObject(const std::string &text) {
  std::istringstream iss(text);
  std::string line;
  std::string last;
  while (std::getline(iss, line)) {
    const auto first = line.find_first_not_of(" \t\r\n");
    if (first == std::string::npos || line[first] != '{') continue;
    last = line.substr(first);
  }
  if (last.empty()) return nlohmann::json();
  return nlohmann::json::parse(last, nullptr, false);
}

std::string audioProbeScript() {
  const char *env = std::getenv("PHOENIX_ONNX_AUDIO_PROBE");
  if (env && *env) return env;
  return "tools/local_onnx_audio_probe.py";
}

}  // namespace

AudioOnnxProbeResult probeAudioOnnxPipeline(const std::string &encoderPath,
                                            const std::string &decoderPath,
                                            int timeoutMs) {
  AudioOnnxProbeResult r;
  r.encoderPath = encoderPath;
  r.decoderPath = decoderPath;

  std::error_code ec;
  const bool encoderExists =
      !encoderPath.empty() && std::filesystem::is_regular_file(encoderPath, ec);
  const bool decoderExists =
      !decoderPath.empty() && std::filesystem::is_regular_file(decoderPath, ec);
  r.artifactReady = encoderExists && decoderExists;
  if (!r.artifactReady) {
    r.detail = "artifact-missing:";
    if (!encoderExists) r.detail += " encoder";
    if (!decoderExists) r.detail += " decoder";
    return r;
  }

  const std::string py = pythonExecutable();
  if (py.empty() || py.find_first_of(" \t") != std::string::npos) {
    r.detail = "python-interpreter-unavailable";
    return r;
  }

  phoenix::subprocess::RunRequest req;
  req.command = py;
  req.args = {audioProbeScript(), "--encoder", encoderPath, "--decoder", decoderPath};
  req.timeoutMs = timeoutMs > 0 ? timeoutMs : 5000;
  req.maxOutputBytes = 16384;
  const auto started = std::chrono::steady_clock::now();
  const phoenix::subprocess::RunResult run = phoenix::subprocess::run(req);
  const int wallMs = static_cast<int>(
      std::chrono::duration_cast<std::chrono::milliseconds>(
          std::chrono::steady_clock::now() - started)
          .count());

  if (!run.started) {
    r.detail = "probe-failed-to-start: " + run.error;
    return r;
  }
  if (run.timedOut) {
    r.detail = "probe-timeout";
    return r;
  }
  const auto j = parseLastJsonObject(run.stdoutText);
  if (j.is_discarded() || !j.is_object()) {
    r.detail = run.exitCode == 0 ? "probe-invalid-json" : "probe-no-json";
    return r;
  }
  r.artifactReady = j.value("artifactReady", true);
  r.encoderFinite = j.value("encoderFinite", false);
  r.decoderFinite = j.value("decoderFinite", false);
  r.distinctConcepts = j.value("distinctConcepts", 0);
  r.elapsedMs = j.value("elapsedMs", wallMs);
  r.detail = j.value("error", std::string());
  r.runtimeReady = run.exitCode == 0 && j.value("ok", false) && r.encoderFinite &&
                   r.decoderFinite && r.artifactReady;
  if (!r.runtimeReady && r.detail.empty()) r.detail = "probe-not-ready";
  return r;
}

AudioOnnxProbeResult cachedAudioOnnxPipelineProbe(
    const std::string &encoderPath, const std::string &decoderPath,
    int timeoutMs) {
  static std::mutex cacheMu;
  static std::mutex probeMu;
  static std::map<std::string, AudioOnnxProbeResult> cache;
  const std::string key = encoderPath + "\n" + decoderPath;

  {
    std::lock_guard<std::mutex> lock(cacheMu);
    auto it = cache.find(key);
    if (it != cache.end()) {
      AudioOnnxProbeResult hit = it->second;
      hit.cached = true;
      return hit;
    }
  }

  /* Only one process-wide probe runs at a time; a second thread that arrives
     while the first is running waits here and then gets the cached value. */
  std::lock_guard<std::mutex> probeLock(probeMu);
  {
    std::lock_guard<std::mutex> lock(cacheMu);
    auto it = cache.find(key);
    if (it != cache.end()) {
      AudioOnnxProbeResult hit = it->second;
      hit.cached = true;
      return hit;
    }
  }
  AudioOnnxProbeResult r = probeAudioOnnxPipeline(encoderPath, decoderPath, timeoutMs);
  {
    std::lock_guard<std::mutex> lock(cacheMu);
    cache[key] = r;
  }
  return r;
}

std::string toShapeString(const std::vector<int> &shape) {
  std::ostringstream oss;
  for (size_t i = 0; i < shape.size(); ++i) {
    if (i) oss << "x";
    oss << shape[i];
  }
  return oss.str();
}

nlohmann::json runLocalOnnx(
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
  /* The embedded CPython's PYTHONHOME/PYTHONPATH must not leak into the
     spawned system python (which carries numpy); clear them in the child. */
  cmd << "set PYTHONHOME=&& set AI_PYTHON_HOME=&& set PYTHONPATH=&& "
      << py << " "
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

}  // namespace io
}  // namespace phoenix
