/* Minimal standalone repro for the DeploymentMatrix shard hang.
 *
 * AudioLocalOnnxModel::status() calls onnxRuntimeAvailable(), which does:
 *     probe = "<python> -c \"import onnxruntime\" 2>NUL"
 *     FILE *p = _popen(probe.c_str(), "r");
 *     fgets(buf, sizeof(buf), p);      // <-- NO TIMEOUT, blocks until EOF
 * and that runs once per deployment-matrix config (649 configs).
 *
 * This program repeats the exact probe and prints a heartbeat.  Run with
 * tools/test_onnx_probe_repro.ps1 (bounded by the caller) to observe the stall.
 */
#include <cstdio>
#include <string>
#include <chrono>

int main(int argc, char **argv) {
  const int iterations = argc > 1 ? atoi(argv[1]) : 1000;
  const char *py = argc > 2 ? argv[2] : "Python314/python.exe";

  for (int i = 0; i < iterations; ++i) {
    const auto t0 = std::chrono::steady_clock::now();
    std::string probe = std::string(py) + " -c \"import onnxruntime\" 2>NUL";
    FILE *p = _popen(probe.c_str(), "r");
    if (!p) {
      printf("iter %d: _popen failed\n", i);
      return 2;
    }
    char buf[64] = {0};
    const bool ok = (fgets(buf, sizeof(buf), p) != nullptr);
    _pclose(p);
    const auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(
                        std::chrono::steady_clock::now() - t0)
                        .count();
    printf("iter %d: ok=%d ms=%lld\n", i, ok ? 1 : 0, (long long)ms);
    fflush(stdout);
    if (ms > 5000) {
      printf("SLOW PROBE at iter %d (%lld ms)\n", i, (long long)ms);
    }
  }
  printf("done\n");
  return 0;
}
