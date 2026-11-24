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
