/* local_onnx.cpp - Shared C++->Python one-shot ONNX runner helpers */

/* Included FIRST: it pulls winsock2.h on Windows before any other header can
   pull windows.h, and it is the optional warm-encoder seam
   (doc/v10.1/maintenance_20261201_prep.md). */
#include "onnx_warm_client.hpp"

#include "local_onnx.hpp"
#include "phoenix_config.hpp"
#include "subprocess.hpp"

#include <atomic>
#include <algorithm>
#include <cctype>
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

namespace {

std::string trimCopy(const std::string &s) {
  size_t a = 0;
  while (a < s.size() && std::isspace(static_cast<unsigned char>(s[a]))) ++a;
  size_t b = s.size();
  while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) --b;
  return s.substr(a, b - a);
}

std::string lowerCopy(std::string s) {
  for (char &c : s)
    c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  return s;
}

std::string envString(const char *name) {
  const char *v = std::getenv(name);
  return v ? std::string(v) : std::string();
}

std::string lastNonEmptyLine(const std::string &text) {
  std::istringstream iss(text);
  std::string line;
  std::string last;
  while (std::getline(iss, line)) {
    const std::string t = trimCopy(line);
    if (!t.empty()) last = t;
  }
  return last;
}

/* GPU providers are a process-wide fact: probe once.  A CUDA-class provider is
   preferred over DirectML/ROCm because the local ONNX runner passes the
   provider through to onnxruntime's InferenceSession. */
std::string pickGpuProvider(const std::string &providerList) {
  for (const char *name : {"CUDAExecutionProvider", "ROCMExecutionProvider",
                           "DmlExecutionProvider", "TensorrtExecutionProvider"}) {
    if (providerList.find(name) != std::string::npos) return name;
  }
  return "";
}

struct GpuProviderSnapshot {
  std::string providers;
  std::string provider;
};

GpuProviderSnapshot resolvedGpuProviderSnapshot() {
  GpuProviderSnapshot snap;
  const std::string overrideValue = envString("PHOENIX_ONNX_GPU_PROVIDER_OVERRIDE");
  if (!overrideValue.empty()) {
    snap.providers = trimCopy(overrideValue);
    const std::string lower = lowerCopy(snap.providers);
    if (lower != "none" && lower != "cpu" && lower != "disabled") {
      snap.provider = pickGpuProvider(snap.providers);
    }
    return snap;
  }
  static const GpuProviderSnapshot probed = [] {
    GpuProviderSnapshot s;
    std::string out;
    if (probePython({"-c",
                     "import onnxruntime;"
                     "print(','.join(onnxruntime.get_available_providers()))"},
                    &out)) {
      s.providers = lastNonEmptyLine(out);
      s.provider = pickGpuProvider(s.providers);
    }
    return s;
  }();
  return probed;
}

/* Free VRAM is read once per process from nvidia-smi (README-level cheap and
   bounded).  Non-NVIDIA providers (DirectML/ROCm) do not expose an equivalent
   query here, so VRAM stays unknown and the cell falls back honestly rather
   than risking an oversubscribed allocation/TDR. */
long long realFreeVramMiB() {
  static const long long freeMiB = []() -> long long {
    phoenix::subprocess::RunRequest req;
    req.command = "nvidia-smi";
    req.args = {"--query-gpu=memory.free", "--format=csv,noheader,nounits"};
    req.timeoutMs = 5000;
    req.maxOutputBytes = 4096;
    const phoenix::subprocess::RunResult r = phoenix::subprocess::run(req);
    if (!r.started || r.timedOut || r.exitCode != 0) return -1;
    std::istringstream iss(r.stdoutText);
    std::string line;
    long long best = -1;
    while (std::getline(iss, line)) {
      const std::string t = trimCopy(line);
      if (t.empty()) continue;
      try {
        const long long v = std::stoll(t);
        if (v >= 0 && (best < 0 || v < best)) best = v;
      } catch (...) {
      }
    }
    return best;
  }();
  return freeMiB;
}

}  // namespace

bool requireDeclaredBackend() {
  return phoenix::resolveConfig<bool>(
      "io.readiness.requireDeclaredBackend", false,
      "IO_READINESS_REQUIRE_DECLARED_BACKEND");
}

bool declaredBackendSatisfied(const std::string &requested,
                              const std::string &selected) {
  if (requested.empty()) return false;
  if (requested == "auto") {
    return selected == "cpu" || selected == "gpu" || selected == "bpu" ||
           selected == "js";
  }
  return requested == selected;
}

nlohmann::json ReadinessContract::toJson() const {
  return {{"requested", requested},
          {"selected", selected},
          {"executionMode", executionMode},
          {"artifactReady", artifactReady},
          {"runtimeReady", runtimeReady},
          {"fallbackUsed", fallbackUsed},
          {"fallbackAllowed", fallbackAllowed},
          {"requireDeclaredBackend", requireDeclaredBackend},
          {"ready", ready},
          {"reason", reason}};
}

ReadinessContract evaluateReadiness(const std::string &requested,
                                    const std::string &selected,
                                    const std::string &executionMode,
                                    bool artifactReady, bool runtimeReady,
                                    const std::string &fallbackReason,
                                    int requireOverride) {
  ReadinessContract c;
  c.requested = requested;
  c.selected = selected;
  c.executionMode = executionMode;
  c.artifactReady = artifactReady;
  c.runtimeReady = runtimeReady;
  c.requireDeclaredBackend =
      requireOverride >= 0 ? (requireOverride != 0) : requireDeclaredBackend();
  c.fallbackAllowed = !c.requireDeclaredBackend;

  const bool satisfied = declaredBackendSatisfied(requested, selected);
  c.fallbackUsed = !satisfied && requested != "auto" && !requested.empty() &&
                   !selected.empty() && selected != "unavailable";

  if (c.fallbackUsed) {
    c.reason = fallbackReason.empty()
                   ? ("declared " + requested + " unavailable; selected " +
                      selected)
                   : fallbackReason;
  } else if (!artifactReady || !runtimeReady) {
    c.reason = fallbackReason;
  }
  auto appendReason = [&c](const std::string &part) {
    if (part.empty()) return;
    if (!c.reason.empty()) c.reason += "; ";
    c.reason += part;
  };
  if (!artifactReady) appendReason("artifact-missing");
  if (!runtimeReady) appendReason("runtime-unavailable");

  if (c.requireDeclaredBackend && c.fallbackUsed &&
      c.reason.rfind("fallback:", 0) != 0) {
    c.reason = "fallback: " + c.reason;
  }

  c.ready = artifactReady && runtimeReady &&
            (satisfied || (c.fallbackAllowed && c.fallbackUsed));
  return c;
}

void applyReadinessContract(nlohmann::json &status,
                            const ReadinessContract &contract) {
  status["requestedBackend"] = contract.requested;
  status["selectedBackend"] = contract.selected;
  status["executionMode"] = contract.executionMode;
  status["artifactReady"] = contract.artifactReady;
  status["runtimeReady"] = contract.runtimeReady;
  status["fallbackUsed"] = contract.fallbackUsed;
  status["fallbackAllowed"] = contract.fallbackAllowed;
  status["requireDeclaredBackend"] = contract.requireDeclaredBackend;
  status["reason"] = contract.reason;
  status["ready"] = contract.ready;
  status["readiness"] = contract.toJson();
}

bool onnxGpuProviderAvailable() {
  return !resolvedGpuProviderSnapshot().provider.empty();
}

nlohmann::json GpuDecision::toJson() const {
  return {{"gpuEnabled", gpuEnabled},
          {"providerAvailable", providerAvailable},
          {"provider", provider},
          {"providers", providers},
          {"vramKnown", vramKnown},
          {"freeVramMiB", freeVramMiB},
          {"neededMiB", neededMiB},
          {"headroomMiB", headroomMiB},
          {"usable", usable},
          {"reason", reason}};
}

GpuDecision decideOnnxGpuForModel(const std::string &modelPath) {
  GpuDecision d;
  d.gpuEnabled = phoenix::resolveConfig<bool>("io.readiness.gpuEnabled", true,
                                              "IO_READINESS_GPU_ENABLED");
  const GpuProviderSnapshot snap = resolvedGpuProviderSnapshot();
  d.providers = snap.providers;
  d.provider = snap.provider;
  d.providerAvailable = !snap.provider.empty();

  const std::string vramOverride = envString("PHOENIX_ONNX_GPU_FREE_VRAM_MIB");
  if (!vramOverride.empty()) {
    try {
      d.freeVramMiB = std::stoll(vramOverride);
      d.vramKnown = d.freeVramMiB >= 0;
    } catch (...) {
      d.vramKnown = false;
      d.freeVramMiB = -1;
    }
  } else if (d.providerAvailable &&
             (d.provider.find("CUDA") != std::string::npos ||
              d.provider.find("Tensorrt") != std::string::npos)) {
    d.freeVramMiB = realFreeVramMiB();
    d.vramKnown = d.freeVramMiB >= 0;
  }

  d.headroomMiB = phoenix::resolveConfig<long long>(
      "io.readiness.gpuVramHeadroomMiB", 1024LL,
      "IO_READINESS_GPU_VRAM_HEADROOM_MIB");
  if (d.headroomMiB < 0) d.headroomMiB = 0;

  const long long configuredNeeded = phoenix::resolveConfig<long long>(
      "io.readiness.gpuNeededMiB", 0LL, "IO_READINESS_GPU_NEEDED_MIB");
  std::error_code ec;
  const auto bytes = std::filesystem::file_size(modelPath, ec);
  const long long sizeMiB =
      (!ec && bytes > 0)
          ? static_cast<long long>((static_cast<unsigned long long>(bytes) +
                                    (1024ULL * 1024ULL - 1)) /
                                   (1024ULL * 1024ULL))
          : 0;
  d.neededMiB = configuredNeeded > 0
                    ? configuredNeeded
                    : std::max<long long>(256, sizeMiB + 256);

  if (!d.gpuEnabled) {
    d.reason = "gpu-disabled-by-config";
    return d;
  }
  if (!d.providerAvailable) {
    d.reason = "gpu-provider-unavailable: providers=" +
               (d.providers.empty() ? std::string("none") : d.providers);
    return d;
  }
  if (!d.vramKnown) {
    d.reason = "gpu-free-vram-unknown: provider=" + d.provider;
    return d;
  }
  if (d.freeVramMiB < d.neededMiB + d.headroomMiB) {
    d.reason = "gpu-insufficient-free-vram: free=" +
               std::to_string(d.freeVramMiB) + "MiB needed=" +
               std::to_string(d.neededMiB) + "MiB headroom=" +
               std::to_string(d.headroomMiB) + "MiB";
    return d;
  }
  d.usable = true;
  return d;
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
  /* v10.1 maintenance 2026-12-01: warm encoder seam.  When AI_WARM_ONNX=1 the
     SAME float32 tensor is posted to the persistent localhost service instead
     of spawning tools/local_onnx_runner.py.  Every failure (disabled, down,
     timeout, protocol, size mismatch) returns ok=false here and execution
     falls through to the shipped one-shot path below -- the seam is strictly
     fail-open.  GPU calls stay on the one-shot path so the existing provider
     validation/semantics are unchanged. */
  if (!gpu && warm::warmOnnxEnabled()) {
    nlohmann::json warmResult =
        warm::warmOnnxEncode(modelPath, inputName, inputShape, inputFloats,
                             outputName, outputShape);
    if (warmResult.value("ok", false)) return warmResult;
  }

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
  result["warm"] = false;  // one-shot fallback ran (seam disabled or unavailable)
  return result;
}

nlohmann::json warmOnnxSeamStatus() { return warm::warmOnnxSeamStatus(); }

}  // namespace io
}  // namespace phoenix
