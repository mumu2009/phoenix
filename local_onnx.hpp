/* local_onnx.hpp - Shared C++->Python one-shot ONNX runner helpers */

#ifndef PHOENIX_LOCAL_ONNX_HPP
#define PHOENIX_LOCAL_ONNX_HPP

#include <nlohmann/json.hpp>
#include <filesystem>
#include <string>
#include <vector>

namespace phoenix {
namespace io {

std::filesystem::path temporaryOnnxPath();
std::string pythonExecutable();
std::string toShapeString(const std::vector<int> &shape);

/* ---------------------------------------------------------------------------
 * v10.1 unified readiness contract (2026-11-26)
 *
 * Every model status() reports the SAME seven fields, whatever the backend:
 *
 *   requested      declared backend from the effective deployment record
 *                  (model_deployment.localBackend; remote/server-client for
 *                  network placements; "auto" for an auto declaration)
 *   selected       backend actually executing (cpu/gpu/bpu/remote/...)
 *   executionMode  onnx-runner | hbdnn | fallback | http-json | client-side |
 *                  unavailable
 *   artifactReady  the model artifact needed by `selected` exists
 *   runtimeReady   the runtime needed by `selected` is usable
 *   fallbackUsed   selected != requested for a specific declaration (a
 *                  declared bpu/gpu cell executed on the CPU ONNX runner)
 *   reason         why the cell is not ready, and/or why it fell back
 *
 * Readiness is defined exactly as:
 *
 *   ready = artifactReady && runtimeReady &&
 *           (selected == requested || fallbackAllowed)
 *
 * where `fallbackAllowed = !io.readiness.requireDeclaredBackend`
 * (env IO_READINESS_REQUIRE_DECLARED_BACKEND).  The default is false: a
 * declared bpu/gpu cell that honestly reports selected=cpu + fallbackUsed=true
 * is ready and traceable.  With requireDeclaredBackend=true (strict) the same
 * cell is NOT ready and reason starts with "fallback:".
 *
 * "auto" is a declaration, not a specific backend: any of cpu/gpu/bpu
 * satisfies it and is not a fallback.
 * ------------------------------------------------------------------------- */
struct ReadinessContract {
  std::string requested;
  std::string selected;
  std::string executionMode;
  bool artifactReady = false;
  bool runtimeReady = false;
  bool fallbackUsed = false;
  bool fallbackAllowed = true;
  bool requireDeclaredBackend = false;
  bool ready = false;
  std::string reason;

  nlohmann::json toJson() const;
};

bool requireDeclaredBackend();
bool declaredBackendSatisfied(const std::string &requested,
                              const std::string &selected);

/* Build the contract.  `requireOverride`: -1 = read the config/env policy,
   0/1 = force that policy (tests and matrix strict-mode accounting). */
ReadinessContract evaluateReadiness(const std::string &requested,
                                    const std::string &selected,
                                    const std::string &executionMode,
                                    bool artifactReady, bool runtimeReady,
                                    const std::string &fallbackReason = "",
                                    int requireOverride = -1);

/* Writes the flat contract fields (requestedBackend/selectedBackend/
   executionMode/artifactReady/runtimeReady/fallbackUsed/reason/ready) plus a
   nested "readiness" object into a model status JSON.  Existing fields are
   preserved. */
void applyReadinessContract(nlohmann::json &status,
                            const ReadinessContract &contract);

/* v10.2 G1 observability: bounded, once-per-process probes used ONLY for
   status() reporting.  They never change which model/backend is selected.
   `onnxRunnerRuntimeAvailable` is the corrected form of the historical audio
   probe (exit code 0, not "did the child print something"), so status can say
   whether the C++->Python ONNX runner is actually usable.
   `onnxGpuProviderAvailable` reports whether the runner's onnxruntime exposes
   a real GPU provider (CUDA/TensorRT/ROCM/Dml); a `localBackend=gpu` cell on a
   CPU-only onnxruntime must not be reported as a GPU-ready cell. */
bool onnxRunnerRuntimeAvailable();
bool onnxGpuProviderAvailable();

/* ---------------------------------------------------------------------------
 * v10.1 real GPU path probe (2026-11-26)
 *
 * The GPU provider list is probed once per process (and, when a provider is
 * present, free VRAM is read once from `nvidia-smi`).  A gpu-requested cell is
 * allowed to execute on the GPU ONLY when
 *   io.readiness.gpuEnabled (default true)
 *   && a CUDA/ROCM/DML/TensorRT provider is exposed by onnxruntime
 *   && free VRAM >= neededMiB + io.readiness.gpuVramHeadroomMiB (default 1024)
 * No oversubscription is attempted: otherwise the cell is an explicit CPU
 * fallback with the reason recorded.  `neededMiB` is the ONNX artifact size
 * plus a 256 MiB runtime/activation reserve unless io.readiness.gpuNeededMiB
 * overrides it.
 *
 * Tests may override the hardware probe with
 *   PHOENIX_ONNX_GPU_PROVIDER_OVERRIDE=<provider|none>
 *   PHOENIX_ONNX_GPU_FREE_VRAM_MIB=<n|-1>
 * so the "provider present" branch can be pinned without a GPU.
 * ------------------------------------------------------------------------- */
struct GpuDecision {
  bool gpuEnabled = true;
  bool providerAvailable = false;
  std::string provider;
  std::string providers;
  bool vramKnown = false;
  long long freeVramMiB = -1;
  long long neededMiB = 0;
  long long headroomMiB = 1024;
  bool usable = false;
  std::string reason;

  nlohmann::json toJson() const;
};

GpuDecision decideOnnxGpuForModel(const std::string &modelPath);

/* v10.2 audio readiness fix: the shipped speech encoder/decoder pair is a real
   CPU ONNX artifact, but the historical readiness probe only ran
   `python -c "import onnxruntime"` and required printed output (the import is
   silent), so it always reported not-ready and gated the ONNX path off.
   `probeAudioOnnxPipeline` is the honest replacement: it loads both ONNX
   sessions and runs one deterministic 16 000-sample signal through the encoder,
   a second deterministic signal to prove input dependence, and the resulting
   concept through the decoder.  It is hard-bounded by `timeoutMs` (default
   5 s) through `subprocess::run`; a missing artifact never spawns python.

   `cachedAudioOnnxPipelineProbe` memoizes the result once per process per
   artifact pair, so a status() call in a 649-config matrix run costs one
   bounded probe at most.  Both functions are read-only. */
struct AudioOnnxProbeResult {
  bool artifactReady{false};
  bool runtimeReady{false};
  bool encoderFinite{false};
  bool decoderFinite{false};
  int distinctConcepts{0};
  int elapsedMs{0};
  bool cached{false};
  std::string encoderPath;
  std::string decoderPath;
  std::string detail;
};

AudioOnnxProbeResult probeAudioOnnxPipeline(const std::string &encoderPath,
                                            const std::string &decoderPath,
                                            int timeoutMs = 5000);
AudioOnnxProbeResult cachedAudioOnnxPipelineProbe(
    const std::string &encoderPath, const std::string &decoderPath,
    int timeoutMs = 5000);
nlohmann::json runLocalOnnx(
    const std::string &modelPath,
    const std::string &inputName,
    const std::vector<int> &inputShape,
    const std::vector<float> &inputFloats,
    const std::string &outputName,
    const std::vector<int> &outputShape,
    bool gpu);

/* v10.1 maintenance 2026-12-01: warm-encoder seam counters for status().
   `runLocalOnnx` routes CPU tensors through the persistent localhost service
   when AI_WARM_ONNX=1 and falls back to the one-shot runner on ANY error.
   This returns {enabled, host, port, attempts, success, fallbacks,
   transportErrors, protocolErrors, meanTransportMs} and never probes the
   service (no I/O, safe in status()). */
nlohmann::json warmOnnxSeamStatus();

}  // namespace io
}  // namespace phoenix

#endif  // PHOENIX_LOCAL_ONNX_HPP
