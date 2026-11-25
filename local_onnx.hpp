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

}  // namespace io
}  // namespace phoenix

#endif  // PHOENIX_LOCAL_ONNX_HPP
