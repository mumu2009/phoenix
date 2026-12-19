/* external_mixed_modal_io.cpp - Implementation for external mixed-modal I/O */

#include "external_mixed_modal_io.hpp"
#include "video_model.hpp"
#include "audio_model.hpp"
#include "multimodal_world_model.hpp"
#include "phoenix_config.hpp"
#include "transformer.hpp"
#include "subprocess.hpp"
#include "io_matrix_artifact_store.hpp"
#include "matrix_respawn_policy.hpp"
#include "meme_producer.hpp"
#include "audio_env_unit_wiring.hpp"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <filesystem>
#include <iostream>
#include <limits>
#include <numeric>
#include <fstream>
#include <memory>
#include <mutex>
#include <random>
#include <sstream>
#include <thread>
#include <unordered_map>
#include <unordered_set>

#ifdef HAVE_SQLITE
#include <sqlite3.h>
#endif

namespace phoenix {
namespace io {

/* ===========================================================================
   v10.1 SIGNAL-MATRIX BRIDGE (io.matrix.*, default OFF)
   ===========================================================================
   The 128-d concept vector stays the legacy view; the per-patch matrix
   ([576,4096] image, [F,4096] audio @ 40 ms) is produced out of band by
   tools/matrix_runner.py (the validated tools/llava_signal_matrix.py and
   tools/audio_signal_matrix.py pipelines).  Production is asynchronous with a
   bounded queue + drop-with-log so a 20-25 s one-shot matrix job can never
   block a mission tick.  Rows land in runtime_store/matrices/<key>.f32 and are
   NOT forced through 128-d (io.matrix.maxRows caps only the pipeline view).
   =========================================================================== */
namespace {

constexpr uint64_t kFnvOffset = 1469598103934665603ULL;
constexpr uint64_t kFnvPrime = 1099511628211ULL;

uint64_t fnv1a(const uint8_t *data, size_t n, uint64_t seed) {
    uint64_t h = kFnvOffset ^ seed;
    for (size_t i = 0; i < n; ++i) {
        h ^= static_cast<uint64_t>(data[i]);
        h *= kFnvPrime;
    }
    return h;
}

std::string hex16(uint64_t v) {
    static const char *digits = "0123456789abcdef";
    std::string out(16, '0');
    for (int i = 15; i >= 0; --i) {
        out[static_cast<size_t>(i)] = digits[v & 0xF];
        v >>= 4;
    }
    return out;
}

bool matrixFlagEnabled() {
    return phoenix::resolveConfig<bool>("io.matrix.enabled", false,
                                        "AI_IO_MATRIX_ENABLED");
}

int matrixInt(const char *dotPath, const char *envName, int fallback) {
    int v = phoenix::resolveConfig<int>(dotPath, fallback, envName);
    return v < 0 ? 0 : v;
}

std::string matrixStr(const char *dotPath, const char *envName,
                      const std::string &fallback) {
    return phoenix::resolveConfig<std::string>(dotPath, fallback, envName);
}

std::string matrixDirPath() {
    std::string dir = matrixStr("io.matrix.dir", "AI_IO_MATRIX_DIR",
                                "./runtime_store/matrices");
    if (dir.empty()) dir = "./runtime_store/matrices";
    return dir;
}

int matrixMaxQueue() {
    int v = matrixInt("io.matrix.maxQueue", "AI_IO_MATRIX_MAX_QUEUE", 2);
    return v < 1 ? 1 : v;
}

int matrixMaxRows() { /* pipeline view cap; 0 = all */
    return matrixInt("io.matrix.maxRows", "AI_IO_MATRIX_MAX_ROWS", 64);
}

int matrixThreads() {
    int v = matrixInt("io.matrix.threads", "AI_IO_MATRIX_THREADS", 8);
    return v < 1 ? 1 : v;
}

int matrixTimeoutMs() {
    int v = matrixInt("io.matrix.timeoutMs", "AI_IO_MATRIX_TIMEOUT_MS", 180000);
    return v < 1000 ? 1000 : v;
}

std::string matrixPythonFor(const std::string &modality) {
    if (modality == "audio") {
        /* Qwen2-Audio path needs onnxruntime + transformers in one env. */
        return matrixStr("io.matrix.pythonAudio", "AI_IO_MATRIX_PY_AUDIO",
                         "./runtime_store/venvs/vision-cu111/Scripts/python.exe");
    }
    /* LLaVA vision_tower + projector path needs torch + transformers. */
    return matrixStr("io.matrix.pythonImage", "AI_IO_MATRIX_PY_IMAGE",
                     "./runtime_store/venv_lve_cpu/Scripts/python.exe");
}

std::string matrixMimeExt(const std::string &mime, const std::string &modality) {
    std::string m = mime;
    for (auto &c : m) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    if (m.find("png") != std::string::npos) return ".png";
    if (m.find("jpeg") != std::string::npos || m.find("jpg") != std::string::npos) return ".jpg";
    if (m.find("webp") != std::string::npos) return ".webp";
    if (m.find("bmp") != std::string::npos) return ".bmp";
    if (m.find("gif") != std::string::npos) return ".gif";
    if (m.find("wav") != std::string::npos) return ".wav";
    return modality == "audio" ? ".wav" : ".img";
}

std::string matrixKeyFor(MixedModalModality modality,
                         const std::vector<uint8_t> &payload) {
    const uint8_t modByte = static_cast<uint8_t>(modality);
    const uint64_t a = fnv1a(payload.data(), payload.size(), modByte + 0x9E3779B97F4A7C15ULL);
    const uint64_t b = fnv1a(payload.data(), payload.size(), a ^ 0xC2B2AE3D27D4EB4FULL);
    return hex16(a) + hex16(b);
}

struct MatrixJob {
    std::string modality = "image";
    std::vector<uint8_t> payload;
    std::string mime;
    std::string key;
    uint64_t submittedMs = 0;
};

std::string matrixArtifactPath(const std::string &key, const char *ext) {
    return (std::filesystem::path(matrixDirPath()) / (key + ext)).string();
}

struct MatrixMeta {
    bool ok = false;
    int rows = 0;
    int dim = 0;
    int sourceRows = 0;
    std::string error;
    std::string source;
};

bool readMatrixMeta(const std::string &metaPath, MatrixMeta &out) {
    std::ifstream in(metaPath);
    if (!in) return false;
    try {
        nlohmann::json j;
        in >> j;
        out.ok = j.value("ok", false);
        out.rows = j.value("rows", 0);
        out.dim = j.value("dim", 0);
        out.sourceRows = j.value("sourceRows", out.rows);
        out.error = j.value("error", std::string());
        out.source = j.value("source", std::string());
        return true;
    } catch (...) {
        return false;
    }
}

/* Same-directory _popen capture, mirroring video_model.cpp::runLocalOnnx. */
bool runMatrixCommand(const std::string &cmd, std::string &output) {
#ifdef _WIN32
    FILE *pipe = _popen(cmd.c_str(), "r");
    if (!pipe) return false;
    char buf[4096];
    output.clear();
    while (fgets(buf, sizeof(buf), pipe)) output += buf;
    return _pclose(pipe) == 0;
#else
    FILE *pipe = popen(cmd.c_str(), "r");
    if (!pipe) return false;
    char buf[4096];
    output.clear();
    while (fgets(buf, sizeof(buf), pipe)) output += buf;
    return pclose(pipe) == 0;
#endif
}

std::string matrixQuoteIfNeeded(const std::string &s) {
    if (s.find_first_of(" \t\"&|<>^%;") == std::string::npos) return s;
    std::string out;
    out.push_back('"');
    for (char c : s) {
        if (c == '"') out.push_back('"');
        out.push_back(c);
    }
    out.push_back('"');
    return out;
}

/* Mirror video_model.cpp::runLocalOnnx exactly: the python executable is NOT
   quoted (must not contain spaces - validated by the caller) and arguments are
   quoted only when needed.  A leading quoted token breaks _popen's cmd /c
   parsing ("The system cannot find the path specified"). */
std::string matrixBuildCommand(const std::string &python,
                               const std::string &modality,
                               const std::string &inPath,
                               const std::string &f32Path,
                               const std::string &metaPath) {
    std::ostringstream cmd;
    cmd << python
        << " tools/matrix_runner.py"
        << " --modality " << modality
        << " --input " << matrixQuoteIfNeeded(inPath)
        << " --out-f32 " << matrixQuoteIfNeeded(f32Path)
        << " --out-meta " << matrixQuoteIfNeeded(metaPath)
        << " --max-rows 0"
        << " --threads " << matrixThreads()
        << " 2>&1";
    return cmd.str();
}

/* ---------------------------------------------------------------------------
   Persistent matrix service (io.matrix.mode=persistent, default oneshot).
   tools/matrix_service.py loads the LLaVA tower+projector (and Qwen audio
   connector on demand) once and serves matrices over localhost TCP line-JSON,
   removing the ~12-15 s one-shot model load from every image request.  The C++
   side spawns it detached on first use, applies a request timeout, and fails
   open: if the service is unavailable the old one-shot runner is used for that
   job (and if that fails too the unit simply carries no rows).
   --------------------------------------------------------------------------- */
bool matrixPersistentMode() {
    std::string mode = matrixStr("io.matrix.mode", "AI_IO_MATRIX_MODE", "oneshot");
    for (auto &c : mode) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return mode == "persistent" || mode == "service";
}
std::string matrixServiceHost() {
    return matrixStr("io.matrix.serviceHost", "AI_IO_MATRIX_SERVICE_HOST", "127.0.0.1");
}
int matrixServicePort() {
    int v = matrixInt("io.matrix.servicePort", "AI_IO_MATRIX_SERVICE_PORT", 8110);
    return v < 1 || v > 65535 ? 8110 : v;
}
std::string matrixServicePython() {
    return matrixStr("io.matrix.servicePython", "AI_IO_MATRIX_SERVICE_PYTHON",
                     "./runtime_store/venvs/vision-cu111/Scripts/python.exe");
}
std::string matrixServiceScript() {
    return matrixStr("io.matrix.serviceScript", "AI_IO_MATRIX_SERVICE_SCRIPT",
                     "tools/matrix_service.py");
}
std::string matrixServiceModelDir() {
    return matrixStr("io.matrix.serviceModelDir", "AI_IO_MATRIX_SERVICE_MODEL_DIR", "");
}
int matrixServiceStartMs() {
    int v = matrixInt("io.matrix.serviceStartMs", "AI_IO_MATRIX_SERVICE_START_MS", 60000);
    return v < 1000 ? 1000 : v;
}
int matrixServiceTimeoutMs() {
    int v = matrixInt("io.matrix.serviceTimeoutMs", "AI_IO_MATRIX_SERVICE_TIMEOUT_MS", 180000);
    return v < 1000 ? 1000 : v;
}

/* v10.4 bounded auto-respawn: the client used to latch after one spawn attempt
   and never retry a service that died, paying the one-shot fallback forever.
   Flags are default-ON (bounded + fail-open); set
   io.matrix.autoRespawn=false (env AI_IO_MATRIX_AUTO_RESPAWN=0) to go back to
   the old latch behaviour. */
bool matrixAutoRespawnEnabled() {
    return phoenix::resolveConfig<bool>("io.matrix.autoRespawn", true,
                                        "AI_IO_MATRIX_AUTO_RESPAWN");
}
int matrixRespawnMaxAttempts() {
    return matrixInt("io.matrix.respawnMaxAttempts",
                     "AI_IO_MATRIX_RESPAWN_MAX_ATTEMPTS", 3);
}
int matrixRespawnWindowSec() {
    return matrixInt("io.matrix.respawnWindowSec",
                     "AI_IO_MATRIX_RESPAWN_WINDOW_SEC", 600);
}

std::string matrixBase64Encode(const std::vector<uint8_t> &data) {
    static const char *table =
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string out;
    out.reserve(((data.size() + 2) / 3) * 4);
    size_t i = 0;
    for (; i + 2 < data.size(); i += 3) {
        const uint32_t v = (static_cast<uint32_t>(data[i]) << 16) |
                           (static_cast<uint32_t>(data[i + 1]) << 8) |
                           static_cast<uint32_t>(data[i + 2]);
        out.push_back(table[(v >> 18) & 0x3F]);
        out.push_back(table[(v >> 12) & 0x3F]);
        out.push_back(table[(v >> 6) & 0x3F]);
        out.push_back(table[v & 0x3F]);
    }
    if (i < data.size()) {
        const uint32_t v = static_cast<uint32_t>(data[i]) << 16 |
                           (i + 1 < data.size() ? static_cast<uint32_t>(data[i + 1]) << 8 : 0);
        out.push_back(table[(v >> 18) & 0x3F]);
        out.push_back(table[(v >> 12) & 0x3F]);
        out.push_back(i + 1 < data.size() ? table[(v >> 6) & 0x3F] : '=');
        out.push_back('=');
    }
    return out;
}

class MatrixServiceClient {
public:
    static MatrixServiceClient &instance() {
        static MatrixServiceClient inst;
        return inst;
    }

    bool reachable() {
        return phoenix::subprocess::tcpReachable(matrixServiceHost(),
                                                 matrixServicePort(), 300);
    }

    /* Spawn once and wait for the TCP port.  spawnAttempted_ latches so a dead
       python env does not spawn per request; maybeRespawn() is the bounded
       retry path added in v10.4. */
    bool ensureStarted() {
        const std::string host = matrixServiceHost();
        const int port = matrixServicePort();
        if (phoenix::subprocess::tcpReachable(host, port, 300)) return true;
        std::lock_guard<std::mutex> lock(spawnMu_);
        if (phoenix::subprocess::tcpReachable(host, port, 300)) return true;
        if (!spawnAttempted_) {
            spawnAttempted_ = true;
            if (!spawnAndWaitLocked(host, port)) return false;
            respawn_.onSpawnSucceeded();
            return true;
        }
        return false;
    }

    /* v10.4 bounded auto-respawn.  Only when we already spawned once and the
       service is unreachable: max 3 attempts per 10 min, backoff 5/20/60 s.
       Never throws, never blocks beyond one service-start wait, and always
       fail-open to the one-shot runner.  Caller holds no lock. */
    bool maybeRespawn() {
        if (!autoRespawn_) return false;
        const std::string host = matrixServiceHost();
        const int port = matrixServicePort();
        std::lock_guard<std::mutex> lock(spawnMu_);
        if (phoenix::subprocess::tcpReachable(host, port, 300)) {
            respawn_.onSpawnSucceeded();
            spawnError_.clear();
            lastRespawnReason_ = "reachable";
            return false;
        }
        const phoenix::io::MatrixRespawnDecision decision =
            respawn_.evaluate(spawnAttempted_, false);
        lastRespawnReason_ = decision.reason;
        if (!decision.attempt) return false;
        respawn_.onAttemptStarted();
        std::cout << "[io-matrix] service respawn attempt="
                  << decision.attemptNumber
                  << " backoffMs=" << decision.requiredWaitMs << std::endl;
        const bool ok = spawnAndWaitLocked(host, port);
        if (ok) {
            respawn_.onSpawnSucceeded();
            lastRespawnReason_ = "ok";
            std::cout << "[io-matrix] service respawn ok attempt="
                      << decision.attemptNumber << std::endl;
        } else {
            lastRespawnReason_ = "failed";
            std::cout << "[io-matrix] service respawn failed attempt="
                      << decision.attemptNumber << " error=" << spawnError_
                      << std::endl;
        }
        return ok;
    }

    bool request(const std::string &line, std::string &reply, std::string &error) {
        /* Network call outside the lock; the mutable state writes below are
           under spawnMu_ (race-review R3: unprotected std::string read/write is
           the 0xC0000374 class). */
        reply = phoenix::subprocess::tcpExchange(matrixServiceHost(),
                                                 matrixServicePort(), line,
                                                 matrixServiceTimeoutMs());
        std::lock_guard<std::mutex> lock(spawnMu_);
        if (reply.empty()) {
            error = "service-no-reply";
            lastError_ = error;
            lastOk_ = false;
            return false;
        }
        lastOk_ = true;
        return true;
    }

    nlohmann::json status() {
        /* Coherent snapshot: reachability probed outside the lock, all mutable
           fields copied under spawnMu_. */
        const bool reachableNow = reachable();
        std::lock_guard<std::mutex> lock(spawnMu_);
        nlohmann::json j;
        j["mode"] = matrixPersistentMode() ? "persistent" : "oneshot";
        j["host"] = matrixServiceHost();
        j["port"] = matrixServicePort();
        j["reachable"] = reachableNow;
        j["spawnAttempted"] = spawnAttempted_;
        j["spawned"] = spawned_;
        j["spawnError"] = spawnError_;
        j["lastOk"] = lastOk_;
        j["lastError"] = lastError_;
        j["python"] = matrixServicePython();
        j["script"] = matrixServiceScript();
        j["autoRespawn"] = autoRespawn_;
        j["respawnAttempts"] = respawn_.attemptsInWindow();
        j["respawnLastReason"] = lastRespawnReason_;
        return j;
    }

private:
    MatrixServiceClient() {
        phoenix::io::MatrixRespawnConfig cfg;
        const int maxAttempts = matrixRespawnMaxAttempts();
        if (maxAttempts > 0) cfg.maxAttempts = maxAttempts;
        const int windowSec = matrixRespawnWindowSec();
        if (windowSec > 0) cfg.windowMs = static_cast<std::int64_t>(windowSec) * 1000;
        respawn_ = phoenix::io::MatrixRespawnTracker(
            phoenix::io::MatrixRespawnTracker::defaultClock(), cfg);
        autoRespawn_ = matrixAutoRespawnEnabled();
    }

    /* Caller holds spawnMu_.  Spawn detached then poll the TCP port. */
    bool spawnAndWaitLocked(const std::string &host, int port) {
        const std::string python = matrixServicePython();
        std::error_code ec;
        if (!std::filesystem::is_regular_file(python, ec)) {
            spawnError_ = "python not found: " + python;
            std::cout << "[io-matrix] service spawn skipped reason="
                      << spawnError_ << std::endl;
            return false;
        }
        std::vector<std::string> args{
            matrixServiceScript(),
            "--port", std::to_string(port),
            "--threads", std::to_string(matrixThreads()),
            "--max-concurrent", "1",
            "--max-queue", std::to_string(matrixMaxQueue())};
        const std::string modelDir = matrixServiceModelDir();
        if (!modelDir.empty()) {
            args.push_back("--model-dir");
            args.push_back(modelDir);
        }
        spawned_ = phoenix::subprocess::spawnDetached(python, args);
        std::cout << "[io-matrix] service spawn python=" << python
                  << " port=" << port << " spawned=" << spawned_ << std::endl;
        const auto deadline = std::chrono::steady_clock::now() +
                              std::chrono::milliseconds(matrixServiceStartMs());
        while (std::chrono::steady_clock::now() < deadline) {
            if (phoenix::subprocess::tcpReachable(host, port, 300)) {
                std::cout << "[io-matrix] service ready host=" << host
                          << " port=" << port << std::endl;
                return true;
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(300));
        }
        spawnError_ = "service-start-timeout";
        std::cout << "[io-matrix] service start TIMEOUT host=" << host
                  << " port=" << port << std::endl;
        return false;
    }

    std::mutex spawnMu_;
    bool spawnAttempted_ = false;
    bool spawned_ = false;
    bool lastOk_ = false;
    bool autoRespawn_ = true;
    std::string spawnError_;
    std::string lastError_;
    std::string lastRespawnReason_{"not-attempted"};
    phoenix::io::MatrixRespawnTracker respawn_;
};

/* Send one matrix job to the persistent service.  Returns true when the service
   wrote the requested f32+meta files (the caller then uses the normal artifact
   path).  Any failure is reported and the caller falls back to one-shot. */
bool runMatrixServiceJob(const MatrixJob &job, const std::string &f32Path,
                         const std::string &metaPath, std::string &reason) {
    MatrixServiceClient &client = MatrixServiceClient::instance();
    /* v10.4: ensureStarted() latches after the first spawn; if it reports
       unavailable, maybeRespawn() gets the bounded retry (3/10 min) before we
       fall back to the one-shot runner. */
    if (!client.ensureStarted() && !client.maybeRespawn()) {
        reason = "service-unavailable";
        return false;
    }
    try {
        nlohmann::json req;
        req["op"] = "matrix";
        req["modality"] = job.modality;
        req["key"] = job.key;
        req["mime"] = job.mime;
        req["payload_b64"] = matrixBase64Encode(job.payload);
        req["out_f32"] = f32Path;
        req["out_meta"] = metaPath;
        const std::string line = req.dump() + "\n";
        std::string reply;
        std::string error;
        if (!client.request(line, reply, error)) {
            /* v10.4 bounded auto-respawn: retry the spawn (5/20/60 s backoff,
               cap 3 per 10 min) and then retry the request once.  If the
               service is still unreachable/reachable-but-broken we fail open
               to the one-shot path exactly as before. */
            const bool respawned = client.maybeRespawn();
            const bool retry = respawned || client.reachable();
            if (!retry || !client.request(line, reply, error)) {
                reason = error.empty() ? std::string("service-no-reply") : error;
                return false;
            }
        }
        const auto parsed = nlohmann::json::parse(reply, nullptr, false);
        if (parsed.is_discarded() || !parsed.is_object()) {
            reason = "service-bad-reply";
            return false;
        }
        if (!parsed.value("ok", false)) {
            reason = parsed.value("error", std::string("service-error"));
            return false;
        }
        return true;
    } catch (const std::exception &exc) {
        reason = std::string("service-exception: ") + exc.what();
        return false;
    }
}

/* Runtime -> pipeline view: read the raw f32 artifact and cap rows.
   Accepts ANY row dim (>0) - the matrix path is never forced through 128-d.
   The read takes the artifact-store mutex, so publication (see
   io_matrix_artifact_store.hpp::publishArtifact) can never be observed as a
   mixed meta/f32 pair. */
bool readMatrixRows(const std::string &key, std::vector<std::vector<float>> &rows,
                    int &dim, bool capRows) {
    const int maxRows = capRows ? matrixMaxRows() : 0;
    return phoenix::io::matrixstore::readArtifact(matrixDirPath(), key, rows, dim,
                                                  maxRows);
}

/* Bounded async producer: one worker thread, queue cap io.matrix.maxQueue,
   drop-with-log on overflow.  Never joined on the calling thread. */
class MatrixProducer {
public:
    static MatrixProducer &instance() {
        static MatrixProducer inst;
        return inst;
    }

    bool submit(MatrixJob job) {
        std::lock_guard<std::mutex> lock(mu_);
        ensureStartedLocked();
        const int cap = matrixMaxQueue();
        if (static_cast<int>(queue_.size()) >= cap) {
            ++dropped_;
            lastError_ = "queue-full";
            std::cout << "[io-matrix] drop key=" << job.key
                      << " modality=" << job.modality
                      << " reason=queue-full depth=" << queue_.size()
                      << " cap=" << cap << std::endl;
            return false;
        }
        ++queued_;
        lastKey_ = job.key;
        /* Race-review R2: in-flight dedupe for the same content key.  Two
           attaches of identical bytes before the first job finishes used to
           queue duplicate jobs that then raced to publish the same artifact. */
        if (!pendingKeys_.insert(job.key).second) {
            std::cout << "[io-matrix] dedupe key=" << job.key
                      << " modality=" << job.modality
                      << " reason=inflight" << std::endl;
            return true;
        }
        std::cout << "[io-matrix] queued key=" << job.key
                  << " modality=" << job.modality
                  << " bytes=" << job.payload.size()
                  << " depth=" << (queue_.size() + 1) << std::endl;
        queue_.push_back(std::move(job));
        cv_.notify_one();
        return true;
    }

    nlohmann::json status() {
        std::lock_guard<std::mutex> lock(mu_);
        nlohmann::json j;
        j["enabled"] = matrixFlagEnabled();
        j["queueDepth"] = static_cast<int>(queue_.size());
        j["maxQueue"] = matrixMaxQueue();
        j["maxRows"] = matrixMaxRows();
        j["queued"] = queued_;
        j["ready"] = ready_;
        j["failed"] = failed_;
        j["dropped"] = dropped_;
        j["busy"] = busy_;
        j["lastKey"] = lastKey_;
        j["lastRows"] = lastRows_;
        j["lastDim"] = lastDim_;
        j["lastReadyMs"] = lastReadyMs_;
        j["lastError"] = lastError_;
        j["dir"] = matrixDirPath();
        return j;
    }

    ~MatrixProducer() {
        {
            std::lock_guard<std::mutex> lock(mu_);
            stop_ = true;
        }
        cv_.notify_all();
        if (worker_.joinable()) worker_.join();
    }

private:
    MatrixProducer() = default;

    void ensureStartedLocked() {
        if (started_) return;
        started_ = true;
        worker_ = std::thread([this]() { loop(); });
    }

    void loop() {
        for (;;) {
            MatrixJob job;
            {
                std::unique_lock<std::mutex> lock(mu_);
                cv_.wait(lock, [this]() { return stop_ || !queue_.empty(); });
                if (stop_ && queue_.empty()) return;
                job = std::move(queue_.front());
                queue_.pop_front();
                busy_ = true;
            }
            runJob(job);
            {
                std::lock_guard<std::mutex> lock(mu_);
                busy_ = false;
                pendingKeys_.erase(job.key);
            }
        }
    }

    void runJob(const MatrixJob &job) {
        namespace fs = std::filesystem;
        std::error_code ec;
        const auto started = std::chrono::steady_clock::now();
        const std::string dir = matrixDirPath();
        const std::string tmpDir = (fs::path(dir) / "tmp").string();
        fs::create_directories(tmpDir, ec);
        const std::string ext = matrixMimeExt(job.mime, job.modality);
        const std::string inPath = (fs::path(tmpDir) / (job.key + ext)).string();
        const std::string f32Path = (fs::path(tmpDir) / (job.key + ".f32")).string();
        const std::string metaPath = (fs::path(tmpDir) / (job.key + ".json")).string();
        {
            std::ofstream out(inPath, std::ios::binary | std::ios::trunc);
            if (!out) {
                fail(job, "cannot write temp input");
                return;
            }
            out.write(reinterpret_cast<const char *>(job.payload.data()),
                      static_cast<std::streamsize>(job.payload.size()));
            if (!out) {
                fail(job, "cannot write temp input bytes");
                return;
            }
        }
        // Produce the matrix: persistent service first (io.matrix.mode), then
        // the one-shot python runner as fallback.  Both write metaPath/f32Path.
        std::string modeUsed = "oneshot";
        bool produced = false;
        if (matrixPersistentMode()) {
            std::string svcReason;
            if (runMatrixServiceJob(job, f32Path, metaPath, svcReason)) {
                produced = true;
                modeUsed = "persistent";
            } else {
                std::cout << "[io-matrix] service fallback key=" << job.key
                          << " reason=" << svcReason << " -> one-shot" << std::endl;
            }
        }
        std::string out;
        if (!produced) {
            const std::string python = matrixPythonFor(job.modality);
            if (!fs::is_regular_file(python, ec)) {
                fs::remove(inPath, ec);
                fail(job, "python not found: " + python);
                return;
            }
            const std::string cmd =
                matrixBuildCommand(python, job.modality, inPath, f32Path, metaPath);
            const bool rc = runMatrixCommand(cmd, out);
            produced = rc;
            if (produced) modeUsed = matrixPersistentMode() ? "oneshot-fallback" : "oneshot";
        }
        MatrixMeta meta;
        const bool haveMeta = readMatrixMeta(metaPath, meta);
        if (!produced || !haveMeta || !meta.ok) {
            fs::remove(inPath, ec);
            fs::remove(f32Path, ec);
            std::string why = !haveMeta ? "no-meta"
                                       : (meta.error.empty() ? "runner-failed" : meta.error);
            if (out.size() > 400) out = out.substr(out.size() - 400);
            fail(job, why + (out.empty() ? std::string() : (" | " + out)));
            return;
        }
        /* Race-review R2: publish the pair atomically INSIDE the artifact-store
           lock (write-temp already done by the runner/service), so readers can
           never observe old meta + new f32. */
        if (!phoenix::io::matrixstore::publishArtifact(matrixDirPath(), job.key,
                                                       f32Path, metaPath)) {
            fs::remove(inPath, ec);
            fs::remove(f32Path, ec);
            fail(job, "artifact publish failed");
            return;
        }
        fs::remove(inPath, ec);
        const auto elapsedMs = static_cast<uint64_t>(
            std::chrono::duration_cast<std::chrono::milliseconds>(
                std::chrono::steady_clock::now() - started)
                .count());
        {
            std::lock_guard<std::mutex> lock(mu_);
            ++ready_;
            lastRows_ = meta.rows;
            lastDim_ = meta.dim;
            lastReadyMs_ = elapsedMs;
            lastKey_ = job.key;
        }
        std::cout << "[io-matrix] ready key=" << job.key
                  << " modality=" << job.modality
                  << " mode=" << modeUsed
                  << " rows=" << meta.rows << " dim=" << meta.dim
                  << " sourceRows=" << meta.sourceRows
                  << " elapsedMs=" << elapsedMs << std::endl;
    }

    void fail(const MatrixJob &job, const std::string &why) {
        {
            std::lock_guard<std::mutex> lock(mu_);
            ++failed_;
            lastError_ = why;
            lastKey_ = job.key;
        }
        std::cout << "[io-matrix] fail key=" << job.key
                  << " modality=" << job.modality << " reason=" << why
                  << std::endl;
    }

    std::mutex mu_;
    std::condition_variable cv_;
    std::deque<MatrixJob> queue_;
    std::unordered_set<std::string> pendingKeys_; /* in-flight dedupe (R2) */
    std::thread worker_;
    bool started_ = false;
    bool stop_ = false;
    bool busy_ = false;
    uint64_t queued_ = 0;
    uint64_t ready_ = 0;
    uint64_t failed_ = 0;
    uint64_t dropped_ = 0;
    uint64_t lastRows_ = 0;
    uint64_t lastDim_ = 0;
    uint64_t lastReadyMs_ = 0;
    std::string lastKey_;
    std::string lastError_;
};

bool matrixSubmitInternal(MixedModalModality modality,
                          const std::vector<uint8_t> &payload,
                          const std::string &mime, const std::string &key) {
    if (payload.empty() || key.empty()) return false;
    MatrixJob job;
    job.modality = (modality == MixedModalModality::Audio) ? "audio" : "image";
    job.payload = payload;
    job.mime = mime;
    job.key = key;
    job.submittedMs = static_cast<uint64_t>(
        std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::system_clock::now().time_since_epoch())
            .count());
    return MatrixProducer::instance().submit(std::move(job));
}

}  // namespace

bool matrixEnabled() { return matrixFlagEnabled(); }

bool matrixDirectEnabled() {
    return phoenix::resolveConfig<bool>("io.matrix.direct", false,
                                        "AI_IO_MATRIX_DIRECT");
}

std::string matrixContentKey(MixedModalModality modality,
                             const std::vector<uint8_t> &payload) {
    return matrixKeyFor(modality, payload);
}

bool matrixArtifactRows(const std::string &key,
                        std::vector<std::vector<float>> &rows, int &dim) {
    return readMatrixRows(key, rows, dim, /*capRows=*/true);
}

nlohmann::json matrixProducerStatus() { return MatrixProducer::instance().status(); }

nlohmann::json matrixServiceStatus() { return MatrixServiceClient::instance().status(); }

std::string MixedModalPacket::modalityToString(MixedModalModality m) {
    switch (m) {
        case MixedModalModality::Text: return "text";
        case MixedModalModality::Image: return "image";
        case MixedModalModality::Audio: return "audio";
        case MixedModalModality::Video: return "video";
        case MixedModalModality::Sensor: return "sensor";
        case MixedModalModality::Structured: return "structured";
        default: return "unknown";
    }
}

MixedModalModality MixedModalPacket::stringToModality(const std::string &s) {
    static const std::unordered_map<std::string, MixedModalModality> map = {
        {"text", MixedModalModality::Text},
        {"image", MixedModalModality::Image},
        {"audio", MixedModalModality::Audio},
        {"video", MixedModalModality::Video},
        {"sensor", MixedModalModality::Sensor},
        {"structured", MixedModalModality::Structured},
    };
    auto it = map.find(s);
    return it != map.end() ? it->second : MixedModalModality::Unknown;
}

nlohmann::json MixedModalPacket::toJson() const {
    nlohmann::json j;
    j["id"] = id;
    j["modality"] = modalityToString(modality);
    j["payload"] = payload;
    j["mimeType"] = mimeType;
    j["source"] = source;
    j["timestampMs"] = timestampMs;
    j["metadata"] = metadata;
    return j;
}

MixedModalPacket MixedModalPacket::fromJson(const nlohmann::json &j) {
    MixedModalPacket p;
    if (!j.is_object()) return p;
    if (j.contains("id") && j["id"].is_string()) p.id = j["id"].get<std::string>();
    if (j.contains("modality") && j["modality"].is_string()) {
        p.modality = stringToModality(j["modality"].get<std::string>());
    }
    if (j.contains("payload") && j["payload"].is_array()) {
        p.payload = j["payload"].get<std::vector<uint8_t>>();
    }
    if (j.contains("mimeType") && j["mimeType"].is_string()) p.mimeType = j["mimeType"].get<std::string>();
    if (j.contains("source") && j["source"].is_string()) p.source = j["source"].get<std::string>();
    if (j.contains("timestampMs") && j["timestampMs"].is_number_unsigned()) {
        p.timestampMs = j["timestampMs"].get<uint64_t>();
    } else if (p.timestampMs == 0) {
        p.timestampMs = static_cast<uint64_t>(
            std::chrono::duration_cast<std::chrono::milliseconds>(
                std::chrono::system_clock::now().time_since_epoch()).count());
    }
    if (j.contains("metadata") && j["metadata"].is_object()) p.metadata = j["metadata"];
    return p;
}

namespace {

size_t conceptDimension(size_t requested) {
    return requested == 0 ? 64 : std::min<size_t>(requested, 4096);
}

/* Race-review R4: written by concurrent encode()/pretrain threads, read by status(). */
static std::atomic<size_t> gLastRequestedTargetDim{64};

void recordRequestedTargetDim(size_t dim) {
    if (dim > 0) gLastRequestedTargetDim.store(dim, std::memory_order_relaxed);
}

std::vector<float> normalizeConcept(std::vector<float> value) {
    return phoenix::multimodal::normalizeVector(value);
}

/* 2026-11 io-head wiring: the image encoder variant is operator-selected by
   jepa.image.variant / JEPA_IMAGE_VARIANT instead of being hardcoded.  The
   shipped default stays "video-encoder", so a plain restart never changes
   behaviour; the new "vision_resnet50_a1_in1k_adapter" is opt-in via env.
   createImageEncoderWithFallback() fails open to the shipped encoder and logs
   every decision with [io-head].
   2026-11-22: the getters now live in video_model.hpp so the frontend
   /vision/analyze model uses the SAME resolution code as this bridge (they
   were duplicated here before, and the frontend's copy silently used a
   different, legacy default). */

/* Selected (possibly fallback) variant; imageVariantFromMetadata() reports the
   encoder that actually produced the concept, not the requested one. */
std::mutex gSelectedImageEncoderMu;
std::string gSelectedImageEncoder = "video-encoder";

void setSelectedImageEncoder(const std::string &variant) {
    std::lock_guard<std::mutex> lock(gSelectedImageEncoderMu);
    gSelectedImageEncoder = variant;
}

std::string selectedImageEncoder() {
    std::lock_guard<std::mutex> lock(gSelectedImageEncoderMu);
    return gSelectedImageEncoder;
}

VideoModel &videoEncoder(size_t targetDim = 0) {
    static std::mutex mu;
    static std::unordered_map<int, std::unique_ptr<VideoModel>> cache;
    std::lock_guard<std::mutex> lock(mu);
    int key = static_cast<int>(targetDim);
    auto it = cache.find(key);
    if (it != cache.end()) return *it->second;
    auto choice = phoenix::io::createImageEncoderWithFallback(
        phoenix::io::configuredImageEncoderVariant(),
        static_cast<int>(targetDim),
        phoenix::io::configuredImageEncoderBackend());
    setSelectedImageEncoder(choice.variant);
    auto model = std::move(choice.model);
    if (!model) {  // defensive: even the shipped encoder failed to construct
        model = createVideoEncoder("video-encoder", static_cast<int>(targetDim));
    }
    auto &ref = *model;
    cache.emplace(key, std::move(model));
    return ref;
}

VideoModel &videoDecoder(size_t targetDim = 0) {
    static std::mutex mu;
    static std::unordered_map<int, std::unique_ptr<VideoModel>> cache;
    std::lock_guard<std::mutex> lock(mu);
    int key = static_cast<int>(targetDim);
    auto it = cache.find(key);
    if (it != cache.end()) return *it->second;
    /* Decoder stays on the shipped additive decoder: the adapter variant is
       encode-only (VideoLocalOnnxModel clears a decoder that resolves to the
       same best.onnx as the encoder). */
    auto model = createVideoDecoder("video-encoder", static_cast<int>(targetDim));
    auto &ref = *model;
    cache.emplace(key, std::move(model));
    return ref;
}

std::string imageVariantFromMetadata(const nlohmann::json &metadata) {
    (void)metadata;
    return selectedImageEncoder();
}

AudioModel &audioEncoder(size_t targetDim = 0) {
    static std::mutex mu;
    static std::unordered_map<int, std::unique_ptr<AudioModel>> cache;
    std::lock_guard<std::mutex> lock(mu);
    int key = static_cast<int>(targetDim);
    auto it = cache.find(key);
    if (it != cache.end()) return *it->second;
    auto model = createAudioEncoder("audio-encoder", static_cast<int>(targetDim));
    auto &ref = *model;
    cache.emplace(key, std::move(model));
    return ref;
}

AudioModel &audioDecoder(size_t targetDim = 0) {
    static std::mutex mu;
    static std::unordered_map<int, std::unique_ptr<AudioModel>> cache;
    std::lock_guard<std::mutex> lock(mu);
    int key = static_cast<int>(targetDim);
    auto it = cache.find(key);
    if (it != cache.end()) return *it->second;
    auto model = createAudioDecoder("audio-encoder", static_cast<int>(targetDim));
    auto &ref = *model;
    cache.emplace(key, std::move(model));
    return ref;
}

std::string speechVariantFromMetadata(const nlohmann::json &metadata) {
    (void)metadata;
    return "audio-encoder";
}

int sampleRateFromMetadata(const nlohmann::json &metadata) {
    if (metadata.contains("sampleRate") && metadata["sampleRate"].is_number_integer()) {
        return metadata["sampleRate"].get<int>();
    }
    return 16000;
}

std::vector<float> metadataConcept(const nlohmann::json &metadata, size_t dim) {
    for (const char *key : {"conceptVector", "worldModelVector", "encoderVector"}) {
        auto it = metadata.find(key);
        if (it != metadata.end() && it->is_array()) {
            try {
                return normalizeConcept(phoenix::multimodal::projectToDimension(
                    it->get<std::vector<float>>(), dim, 0x574d4f44U));
            } catch (const nlohmann::json::exception &) {
                return {};
            }
        }
    }
    return {};
}

std::vector<float> tokenEncoderConcept(const std::string &text, size_t dim) {
    std::vector<float> vector(dim, 0.0f);
    std::string token;
    auto addToken = [&]() {
        if (token.empty()) return;
        const size_t bucket = std::hash<std::string>{}(token) % dim;
        const size_t companion = std::hash<std::string>{}(token + "#encoder") % dim;
        vector[bucket] += 1.0f;
        vector[companion] += 0.5f;
        token.clear();
    };
    for (unsigned char ch : text) {
        if (std::isalnum(ch) || ch >= 0x80) {
            token.push_back(static_cast<char>(std::tolower(ch)));
        } else {
            addToken();
        }
    }
    addToken();
    return normalizeConcept(std::move(vector));
}

std::vector<float> mediaConcept(const std::vector<uint8_t> &payload, size_t dim, unsigned int seed) {
    std::vector<float> features(dim, 0.0f);
    if (payload.empty()) return features;
    for (size_t i = 0; i < payload.size(); ++i) {
        const float sample = (static_cast<float>(payload[i]) - 127.5f) / 127.5f;
        const size_t primary = (i * 1315423911u + payload[i] + seed) % dim;
        const size_t derivative = (i * 2654435761u + seed) % dim;
        features[primary] += sample;
        if (i > 0) features[derivative] += sample - (static_cast<float>(payload[i - 1]) - 127.5f) / 127.5f;
    }
    return normalizeConcept(std::move(features));
}

/**
 * @brief A persistent concept matrix for multimodal SemanticUnits.
 *
 * Implements a residual-driven associative memory:
 *   - Inference computes the residual between a new concept and the nearest
 *     stored prototype.  If the residual is below the add threshold the
 *     prototype is updated (moving average); otherwise the new concept is
 *     added as a new prototype.  This is the "reasoning optimizes the matrix"
 *     step.
 *   - Pretraining uses the same path but forces an immediate save.
 */
class PersistentConceptMatrix {
 public:
    struct Result {
        phoenix::multimodal::SemanticUnit unit;
        float residual = 0.0f;
        std::string action;
    };

    PersistentConceptMatrix() = default;
    ~PersistentConceptMatrix() {
        bool needSave = false;
        {
            std::lock_guard<std::mutex> lock(mu_);
            needSave = !entries_.empty() || !deletedIds_.empty();
        }
        if (needSave) save();  // save() locks internally
        closeDb();
    }

    Result addOrUpdate(const phoenix::multimodal::SemanticUnit &query, bool pretrain) {
        if (query.semanticVector.empty()) return {query, 0.0f, "empty"};
        Result result;
        bool shouldSave = false;
        {
            std::lock_guard<std::mutex> lock(mu_);
        load();

        int64_t nearestId = -1;
        float sim = 0.0f;
        const bool hasNearest = findNearestLocked(query, nearestId, sim);
        const float residual = hasNearest ? (1.0f - sim) : 1.0f;

        result.residual = residual;

        if (!hasNearest || residual > addThreshold_) {
            if (entries_.size() >= maxEntries_) evictOldestLocked();
            phoenix::multimodal::SemanticUnit u = query;
            if (u.timestampMs == 0) u.timestampMs = nowMs();
            int64_t id = nextId_++;
            Entry e;
            e.unit = std::move(u);
            e.count = 1;
            e.residual = residual;
            e.id = id;
            e.dirty = true;
            maybeRecomputeAndAddToLsh(e, id);
            auto it = entries_.emplace(id, std::move(e));
            result.unit = it.first->second.unit;
            result.action = "added";
            ++additions_;
        } else {
            auto it = entries_.find(nearestId);
            if (it != entries_.end()) {
                Entry &entry = it->second;
                removeFromLsh(entry, nearestId);
                const size_t n = entry.count;
                std::vector<float> &stored = entry.unit.semanticVector;
                const size_t dim = std::min(stored.size(), query.semanticVector.size());
                for (size_t i = 0; i < dim; ++i) {
                    stored[i] = (stored[i] * static_cast<float>(n) + query.semanticVector[i]) / static_cast<float>(n + 1);
                }
                stored = phoenix::multimodal::normalizeVector(stored);
                entry.unit.timestampMs = nowMs();
                entry.unit.metadata["lastResidual"] = std::to_string(residual);
                ++entry.count;
                entry.residual = residual;
                entry.dirty = true;
                maybeRecomputeAndAddToLsh(entry, nearestId);
                result.unit = entry.unit;
                result.action = "updated";
                ++updates_;
            } else {
                result.action = "error";
            }
        }

            shouldSave = (pretrain || ++inferenceSaves_ % 32 == 0);
        }
        if (shouldSave) save();  // SQLite I/O outside the lock (de-locked hot path)
        return result;
    }

    nlohmann::json status() const {
        std::lock_guard<std::mutex> lock(mu_);
        nlohmann::json j;
        j["count"] = entries_.size();
        j["maxEntries"] = maxEntries_;
        j["additions"] = additions_;
        j["updates"] = updates_;
        j["addThreshold"] = addThreshold_;
        j["learnThreshold"] = learnThreshold_;
        j["path"] = path_;
        j["loaded"] = loaded_;
        return j;
    }

    void clear() {
        bool shouldSave = false;
        {
            std::lock_guard<std::mutex> lock(mu_);
            for (const auto &kv : entries_) {
                deletedIds_.push_back(kv.first);
            }
            entries_.clear();
            lshCache_.clear();
            nextId_ = 1;
            loaded_ = true;
            additions_ = 0;
            updates_ = 0;
            inferenceSaves_ = 0;
#ifdef HAVE_SQLITE
            shouldSave = true;
#endif
        }
#ifdef HAVE_SQLITE
        if (shouldSave) save();  // save() locks internally
#else
        std::error_code ec;
        std::filesystem::remove(path_, ec);
        {
            std::lock_guard<std::mutex> lock(mu_);
            deletedIds_.clear();
        }
#endif
    }

 private:
    struct Entry {
        phoenix::multimodal::SemanticUnit unit;
        size_t count = 1;
        float residual = 0.0f;
        int64_t id = 0;
        std::vector<uint64_t> lshSignatures;
        bool dirty = true;
    };

    struct LSHIndex {
        int dim = 0;
        int L = 0;
        int b = 0;
        std::vector<std::vector<float>> hyperplanes;
        std::vector<std::unordered_map<uint64_t, std::vector<int64_t>>> buckets;
    };

    static constexpr int kLshL = 8;
    static constexpr int kLshBits = 16;
    static constexpr size_t kBruteForceLimit = 256;
    static constexpr size_t kDimBruteForceLimit = 32;
    static constexpr float kExactThreshold = 1.0f - 1e-4f;
    static constexpr float kLshFallbackThreshold = 0.95f;
    static constexpr uint64_t kLshSeedA = 0x9E3779B97F4A7C15ULL;
    static constexpr uint64_t kLshSeedB = 0x123456789ABCDEFULL;

    bool bruteForceFindLocked(const phoenix::multimodal::SemanticUnit &query,
                              int64_t &bestId,
                              float &bestSim) const {
        const size_t dim = query.semanticVector.size();
        float best = -1.0f;
        bool found = false;
        int64_t foundId = -1;
        for (const auto &kv : entries_) {
            if (kv.second.unit.semanticVector.size() != dim) continue;
            const float s = phoenix::multimodal::cosineSimilarity(query.semanticVector, kv.second.unit.semanticVector);
            if (s > best) {
                best = s;
                foundId = kv.first;
                found = true;
                if (s >= kExactThreshold) break;
            }
        }
        if (found) {
            bestId = foundId;
            bestSim = best;
        }
        return found;
    }

    bool findNearestLocked(const phoenix::multimodal::SemanticUnit &query,
                           int64_t &bestId,
                           float &bestSim) {
        const size_t dim = query.semanticVector.size();
        const size_t n = entries_.size();
        if (n <= kBruteForceLimit || dim < kDimBruteForceLimit) {
            return bruteForceFindLocked(query, bestId, bestSim);
        }

        LSHIndex *lsh = ensureLshIndex(dim);
        if (!lsh) return bruteForceFindLocked(query, bestId, bestSim);

        const std::vector<uint64_t> qSigs = computeLshSignatures(query.semanticVector, *lsh);
        std::unordered_set<int64_t> candidates;
        candidates.reserve(lsh->L * 16);
        for (int l = 0; l < lsh->L; ++l) {
            const auto &bucket = lsh->buckets[l];
            auto it = bucket.find(qSigs[l]);
            if (it != bucket.end()) {
                for (int64_t id : it->second) candidates.insert(id);
            }
        }

        if (candidates.empty()) {
            return bruteForceFindLocked(query, bestId, bestSim);
        }

        float best = -1.0f;
        bool found = false;
        int64_t foundId = -1;
        for (int64_t id : candidates) {
            auto it = entries_.find(id);
            if (it == entries_.end()) continue;
            if (it->second.unit.semanticVector.size() != dim) continue;
            const float s = phoenix::multimodal::cosineSimilarity(query.semanticVector, it->second.unit.semanticVector);
            if (s > best) {
                best = s;
                foundId = id;
                found = true;
                if (s >= kExactThreshold) break;
            }
        }

        if (!found || best < kLshFallbackThreshold) {
            return bruteForceFindLocked(query, bestId, bestSim);
        }

        bestId = foundId;
        bestSim = best;
        return true;
    }

    void evictOldestLocked() {
        if (entries_.empty()) return;
        int64_t oldestId = -1;
        uint64_t oldestTs = std::numeric_limits<uint64_t>::max();
        for (const auto &kv : entries_) {
            if (kv.second.unit.timestampMs < oldestTs) {
                oldestTs = kv.second.unit.timestampMs;
                oldestId = kv.first;
            }
        }
        if (oldestId < 0) return;
        auto it = entries_.find(oldestId);
        if (it != entries_.end()) {
            removeFromLsh(it->second, oldestId);
            deletedIds_.push_back(oldestId);
            entries_.erase(it);
        }
    }

    uint64_t nowMs() const {
        return static_cast<uint64_t>(
            std::chrono::duration_cast<std::chrono::milliseconds>(
                std::chrono::system_clock::now().time_since_epoch())
                .count());
    }

    std::vector<uint64_t> computeLshSignatures(const std::vector<float> &v,
                                               const LSHIndex &lsh) const {
        std::vector<uint64_t> sigs(lsh.L, 0);
        for (int l = 0; l < lsh.L; ++l) {
            uint64_t sig = 0;
            const float *hp = lsh.hyperplanes[l].data();
            for (int bit = 0; bit < lsh.b; ++bit) {
                const float *p = hp + static_cast<size_t>(bit) * lsh.dim;
                double dot = std::inner_product(v.begin(), v.end(), p, 0.0);
                if (dot >= 0.0) sig |= (1ULL << bit);
            }
            sigs[l] = sig;
        }
        return sigs;
    }

    LSHIndex *ensureLshIndex(size_t dim) {
        auto it = lshCache_.find(dim);
        if (it != lshCache_.end()) return it->second.get();
        if (dim == 0) return nullptr;
        auto lsh = std::make_unique<LSHIndex>();
        lsh->dim = static_cast<int>(dim);
        lsh->L = kLshL;
        lsh->b = kLshBits;
        lsh->hyperplanes.resize(lsh->L, std::vector<float>(lsh->b * lsh->dim));
        lsh->buckets.resize(lsh->L);
        uint64_t seed = static_cast<uint64_t>(dim) * kLshSeedA + kLshSeedB;
        std::mt19937_64 rng(seed);
        std::normal_distribution<double> normal(0.0, 1.0);
        for (int l = 0; l < lsh->L; ++l) {
            for (int bit = 0; bit < lsh->b; ++bit) {
                float *p = lsh->hyperplanes[l].data() + static_cast<size_t>(bit) * lsh->dim;
                double sum2 = 0.0;
                for (int i = 0; i < lsh->dim; ++i) {
                    double v = normal(rng);
                    p[i] = static_cast<float>(v);
                    sum2 += v * v;
                }
                if (sum2 == 0.0) {
                    double inv = 1.0 / std::sqrt(static_cast<double>(dim));
                    for (int i = 0; i < lsh->dim; ++i) p[i] = static_cast<float>(inv);
                } else {
                    double inv = 1.0 / std::sqrt(sum2);
                    for (int i = 0; i < lsh->dim; ++i) p[i] *= static_cast<float>(inv);
                }
            }
        }
        for (auto &kv : entries_) {
            if (kv.second.unit.semanticVector.size() != dim) continue;
            kv.second.lshSignatures = computeLshSignatures(kv.second.unit.semanticVector, *lsh);
            for (int l = 0; l < lsh->L; ++l) {
                lsh->buckets[l][kv.second.lshSignatures[l]].push_back(kv.first);
            }
        }
        LSHIndex *ptr = lsh.get();
        lshCache_[dim] = std::move(lsh);
        return ptr;
    }

    void maybeRecomputeAndAddToLsh(Entry &e, int64_t id) {
        const size_t dim = e.unit.semanticVector.size();
        auto it = lshCache_.find(dim);
        if (it == lshCache_.end()) {
            e.lshSignatures.clear();
            return;
        }
        LSHIndex &lsh = *it->second;
        e.lshSignatures = computeLshSignatures(e.unit.semanticVector, lsh);
        for (int l = 0; l < lsh.L; ++l) {
            lsh.buckets[l][e.lshSignatures[l]].push_back(id);
        }
    }

    void removeFromLsh(Entry &e, int64_t id) {
        if (e.lshSignatures.empty()) return;
        const size_t dim = e.unit.semanticVector.size();
        auto it = lshCache_.find(dim);
        if (it == lshCache_.end()) return;
        LSHIndex &lsh = *it->second;
        if (e.lshSignatures.size() != static_cast<size_t>(lsh.L)) return;
        for (int l = 0; l < lsh.L; ++l) {
            auto bucketIt = lsh.buckets[l].find(e.lshSignatures[l]);
            if (bucketIt == lsh.buckets[l].end()) continue;
            auto &vec = bucketIt->second;
            auto idIt = std::find(vec.begin(), vec.end(), id);
            if (idIt != vec.end()) {
                *idIt = vec.back();
                vec.pop_back();
                if (vec.empty()) lsh.buckets[l].erase(bucketIt);
            }
        }
        e.lshSignatures.clear();
    }

    void load() {
        if (loaded_) return;
#ifdef HAVE_SQLITE
        if (!openDb()) {
            loaded_ = true;
            return;
        }
        const char *sql = "SELECT id, unit_json, count, residual, timestamp_ms FROM concept_matrix;";
        sqlite3_stmt *stmt = nullptr;
        if (sqlite3_prepare_v2(db_, sql, -1, &stmt, nullptr) == SQLITE_OK) {
            while (sqlite3_step(stmt) == SQLITE_ROW) {
                int64_t id = sqlite3_column_int64(stmt, 0);
                const unsigned char *uj = sqlite3_column_text(stmt, 1);
                if (!uj) continue;
                std::string ujStr = reinterpret_cast<const char*>(uj);
                if (ujStr.empty()) continue;
                int count = sqlite3_column_int(stmt, 2);
                double residual = sqlite3_column_double(stmt, 3);
                int64_t ts = sqlite3_column_int64(stmt, 4);
                try {
                    nlohmann::json j = nlohmann::json::parse(ujStr);
                    Entry e;
                    e.unit = phoenix::multimodal::SemanticUnit::fromJson(j);
                    e.count = count > 0 ? static_cast<size_t>(count) : 1;
                    e.residual = static_cast<float>(residual);
                    e.id = id;
                    e.dirty = false;
                    if (e.unit.timestampMs == 0) {
                        e.unit.timestampMs = ts > 0 ? static_cast<uint64_t>(ts) : nowMs();
                    }
                    entries_.emplace(id, std::move(e));
                    if (id >= nextId_) nextId_ = id + 1;
                } catch (...) {}
            }
            sqlite3_finalize(stmt);
        }
#else
        std::ifstream in(path_);
        if (!in) { loaded_ = true; return; }
        try {
            nlohmann::json j;
            in >> j;
            if (j.is_array()) {
                for (const auto &item : j) {
                    if (!item.is_object() || !item.contains("unit")) continue;
                    Entry e;
                    e.unit = phoenix::multimodal::SemanticUnit::fromJson(item["unit"]);
                    e.count = item.value("count", 1u);
                    e.residual = item.value("residual", 0.0f);
                    e.id = nextId_++;
                    e.dirty = false;
                    entries_.emplace(e.id, std::move(e));
                }
            }
        } catch (...) {
            entries_.clear();
        }
#endif
        loaded_ = true;
    }

    bool save() {
    // Locks internally (keeps SQLite I/O off the hot path); callers must NOT
    // hold mu_ when calling.
    std::lock_guard<std::mutex> lock(mu_);
#ifdef HAVE_SQLITE
        if (!openDb()) return false;
        const char *sql = "INSERT OR REPLACE INTO concept_matrix (id, unit_json, count, residual, timestamp_ms) VALUES (?, ?, ?, ?, ?);";
        sqlite3_stmt *stmt = nullptr;
        if (sqlite3_prepare_v2(db_, sql, -1, &stmt, nullptr) != SQLITE_OK) return false;
        execSql("BEGIN TRANSACTION;");
        for (auto &kv : entries_) {
            if (!kv.second.dirty) continue;
            std::string uj = kv.second.unit.toJson().dump();
            sqlite3_bind_int64(stmt, 1, kv.first);
            sqlite3_bind_text(stmt, 2, uj.c_str(), -1, SQLITE_TRANSIENT);
            sqlite3_bind_int64(stmt, 3, static_cast<sqlite3_int64>(kv.second.count));
            sqlite3_bind_double(stmt, 4, static_cast<double>(kv.second.residual));
            sqlite3_bind_int64(stmt, 5, static_cast<sqlite3_int64>(kv.second.unit.timestampMs));
            sqlite3_step(stmt);
            sqlite3_reset(stmt);
            sqlite3_clear_bindings(stmt);
            kv.second.dirty = false;
        }
        sqlite3_finalize(stmt);

        if (!deletedIds_.empty()) {
            const char *delSql = "DELETE FROM concept_matrix WHERE id=?;";
            sqlite3_stmt *delStmt = nullptr;
            if (sqlite3_prepare_v2(db_, delSql, -1, &delStmt, nullptr) == SQLITE_OK) {
                for (int64_t id : deletedIds_) {
                    sqlite3_bind_int64(delStmt, 1, id);
                    sqlite3_step(delStmt);
                    sqlite3_reset(delStmt);
                    sqlite3_clear_bindings(delStmt);
                }
                sqlite3_finalize(delStmt);
            }
            deletedIds_.clear();
        }
        execSql("COMMIT;");
        return true;
#else
        std::error_code ec;
        std::filesystem::create_directories(std::filesystem::path(path_).parent_path(), ec);
        nlohmann::json j = nlohmann::json::array();
        for (const auto &kv : entries_) {
            nlohmann::json item;
            item["unit"] = kv.second.unit.toJson();
            item["count"] = kv.second.count;
            item["residual"] = kv.second.residual;
            j.push_back(item);
        }
        std::ofstream out(path_, std::ios::trunc);
        if (!out) return false;
        out << j.dump(2);
        deletedIds_.clear();
        return static_cast<bool>(out);
#endif
    }

#ifdef HAVE_SQLITE
    bool openDb() {
        if (db_) return true;
        std::error_code ec;
        std::filesystem::create_directories(std::filesystem::path(path_).parent_path(), ec);
        int rc = sqlite3_open(path_.c_str(), &db_);
        if (rc != SQLITE_OK) {
            if (db_) {
                sqlite3_close(db_);
                db_ = nullptr;
            }
            return false;
        }
        execSql("PRAGMA journal_mode=WAL;");
        execSql("PRAGMA synchronous=NORMAL;");
        execSql("CREATE TABLE IF NOT EXISTS concept_matrix ("
                "id INTEGER PRIMARY KEY,"
                "unit_json TEXT NOT NULL,"
                "count INTEGER NOT NULL,"
                "residual REAL NOT NULL,"
                "timestamp_ms INTEGER NOT NULL"
                ");");
        execSql("CREATE INDEX IF NOT EXISTS idx_concept_matrix_ts ON concept_matrix(timestamp_ms);");
        return true;
    }
#endif

    void closeDb() {
#ifdef HAVE_SQLITE
        if (db_) {
            sqlite3_close(db_);
            db_ = nullptr;
        }
#endif
    }

    bool execSql(const std::string &sql) {
#ifdef HAVE_SQLITE
        if (!db_) return false;
        char *err = nullptr;
        int rc = sqlite3_exec(db_, sql.c_str(), nullptr, nullptr, &err);
        if (rc != SQLITE_OK) {
            if (err) sqlite3_free(err);
            return false;
        }
        return true;
#else
        (void)sql;
        return true;
#endif
    }

    mutable std::mutex mu_;
    std::unordered_map<int64_t, Entry> entries_;
    std::unordered_map<size_t, std::unique_ptr<LSHIndex>> lshCache_;
    std::vector<int64_t> deletedIds_;
    int64_t nextId_ = 1;
    size_t maxEntries_ = 4096;
    float addThreshold_ = 0.5f;
    float learnThreshold_ = 0.2f;
#ifdef HAVE_SQLITE
    std::string path_ = "runtime_store/concept_matrix.db";
    sqlite3 *db_ = nullptr;
#else
    std::string path_ = "runtime_store/concept_matrix.json";
#endif
    bool loaded_ = false;
    size_t additions_ = 0;
    size_t updates_ = 0;
    size_t inferenceSaves_ = 0;
};

PersistentConceptMatrix gConceptMatrix;

constexpr const char *kDefaultTextEncoderCheckpoint = "runtime_store/transformer_text_encoder.json";

struct TransformerTextEncoder {
    transformer::TransformerParams params_;
    std::unique_ptr<transformer::TransformerModel> model_;
    std::unique_ptr<transformer::Tokenizer> tokenizer_;
    bool loaded_ = false;
    std::string checkpointPath_;
    std::string loadError_;

    static transformer::TransformerParams paramsFromJson(const nlohmann::json &j) {
        transformer::TransformerParams p;
        if (!j.is_object()) return p;
        if (j.contains("vocabSize") && j["vocabSize"].is_number_integer()) p.vocabSize = j["vocabSize"].get<int>();
        if (j.contains("dModel") && j["dModel"].is_number_integer()) p.dModel = j["dModel"].get<int>();
        if (j.contains("nHeads") && j["nHeads"].is_number_integer()) p.nHeads = j["nHeads"].get<int>();
        if (j.contains("nLayers") && j["nLayers"].is_number_integer()) p.nLayers = j["nLayers"].get<int>();
        if (j.contains("dFF") && j["dFF"].is_number_integer()) p.dFF = j["dFF"].get<int>();
        if (j.contains("maxLen") && j["maxLen"].is_number_integer()) p.maxLen = j["maxLen"].get<int>();
        if (j.contains("maxTokens") && j["maxTokens"].is_number_integer()) p.maxTokens = j["maxTokens"].get<int>();
        if (j.contains("tokenizerMode") && j["tokenizerMode"].is_string()) p.tokenizerMode = j["tokenizerMode"].get<std::string>();
        return p;
    }

    explicit TransformerTextEncoder(std::string checkpointPath)
        : params_(transformer::TransformerParams{}), tokenizer_(std::make_unique<transformer::Tokenizer>(params_.vocabSize, params_.tokenizerMode)), checkpointPath_(std::move(checkpointPath)) {}

    void load() {
        if (loaded_ || checkpointPath_.empty()) return;
        std::ifstream input(checkpointPath_);
        if (!input) {
            loadError_ = "checkpoint not found";
            return;
        }
        try {
            nlohmann::json state;
            input >> state;
            nlohmann::json pjson = (state.is_object() && state.contains("params") && state["params"].is_object()) ? state["params"] : state;
            params_ = paramsFromJson(pjson);
            tokenizer_ = std::make_unique<transformer::Tokenizer>(params_.vocabSize, params_.tokenizerMode);
            model_ = std::make_unique<transformer::TransformerModel>(params_);
            if (state.is_object() && state.contains("stateDict") && state["stateDict"].is_object()) {
                std::string err;
                (void)model_->loadStateDict(state["stateDict"], err);
                loadError_ = err;
            }
            loaded_ = true;
        } catch (const std::exception &ex) {
            loadError_ = ex.what();
            model_.reset();
            loaded_ = false;
        }
    }

    std::vector<float> encode(const std::string &text, size_t dim) {
        if (!loaded_) load();
        if (!model_) return {};
        if (!tokenizer_) return {};
        auto tokens = tokenizer_->encode(text, params_.maxLen, false);
        if (tokens.empty()) return {};
        auto hidden = model_->encode(tokens);
        if (hidden.empty() || hidden[0].empty()) return {};
        std::vector<float> pooled(hidden[0].size(), 0.0f);
        for (const auto &row : hidden) {
            for (size_t i = 0; i < pooled.size() && i < row.size(); ++i) {
                pooled[i] += row[i];
            }
        }
        const float invN = 1.0f / static_cast<float>(hidden.size());
        for (float &v : pooled) v *= invN;
        auto conceptVector = phoenix::multimodal::projectToDimension(pooled, dim, 0x54455845U);
        return normalizeConcept(std::move(conceptVector));
    }

    nlohmann::json status() const {
        nlohmann::json j;
        j["loaded"] = loaded_;
        j["checkpoint"] = checkpointPath_;
        if (!loadError_.empty()) j["error"] = loadError_;
        if (loaded_) {
            j["params"] = {{"vocabSize", params_.vocabSize}, {"dModel", params_.dModel}, {"nHeads", params_.nHeads}, {"nLayers", params_.nLayers}, {"tokenizerMode", params_.tokenizerMode}};
        }
        return j;
    }
};

std::mutex gTextEncoderMutex;
std::unique_ptr<TransformerTextEncoder> gTextEncoder;

std::string textEncoderCheckpointFromMetadata(const nlohmann::json &metadata) {
    if (metadata.contains("textEncoderCheckpoint") && metadata["textEncoderCheckpoint"].is_string()) {
        return metadata["textEncoderCheckpoint"].get<std::string>();
    }
    return kDefaultTextEncoderCheckpoint;
}

std::vector<float> transformerTextEncoderConcept(const std::string &text, size_t dim, const std::string &checkpointPath) {
    if (checkpointPath.empty()) return tokenEncoderConcept(text, dim);
    std::lock_guard<std::mutex> lock(gTextEncoderMutex);
    if (!gTextEncoder || gTextEncoder->checkpointPath_ != checkpointPath) {
        gTextEncoder = std::make_unique<TransformerTextEncoder>(checkpointPath);
    }
    auto encoded = gTextEncoder->encode(text, dim);
    if (encoded.empty()) return tokenEncoderConcept(text, dim);
    return encoded;
}

nlohmann::json textEncoderStatus() {
    std::lock_guard<std::mutex> lock(gTextEncoderMutex);
    if (gTextEncoder) return gTextEncoder->status();
    nlohmann::json j;
    j["loaded"] = false;
    j["checkpoint"] = kDefaultTextEncoderCheckpoint;
    j["note"] = "not initialized; using token-encoder fallback";
    return j;
}

phoenix::multimodal::Modality semanticModality(MixedModalModality modality) {
    switch (modality) {
        case MixedModalModality::Image: return phoenix::multimodal::Modality::Image;
        case MixedModalModality::Audio: return phoenix::multimodal::Modality::Audio;
        case MixedModalModality::Video: return phoenix::multimodal::Modality::Video;
        case MixedModalModality::Sensor: return phoenix::multimodal::Modality::Sensor;
        case MixedModalModality::Structured: return phoenix::multimodal::Modality::Structured;
        default: return phoenix::multimodal::Modality::Text;
    }
}

}  // namespace

/**
 * @brief Encode an external mixed-modal packet into a modality-agnostic SemanticUnit.
 *
 * Resolution order:
 *   1. If metadata carries a pre-computed concept/world-model/encoder vector, use it.
 *   2. Text payloads are tokenised with a lightweight encoder adapter.
 *   3. Image/Video payloads are dispatched to the external LLaVA-based image world model.
 *      The mean unit query becomes the semantic vector; the per-patch unit query
 *      sequence is preserved for attention-based decoding.
 *   4. Audio payloads are dispatched to the external Qwen2-Audio world model.
 *   5. Structured/sensor payloads fall back to a generic hashed concept.
 *   6. The resulting SemanticUnit is submitted to the persistent ConceptMatrix.
 *      The residual to the nearest prototype is used to either add a new prototype
 *      (large residual) or refine an existing one (small residual).  The returned
 *      unit carries the matrix-corrected concept vector.
 */
phoenix::multimodal::SemanticUnit MixedModalConceptBridge::encode(const MixedModalPacket &packet,
                                                                   size_t targetDim,
                                                                   const std::string &contentHint) {
    recordRequestedTargetDim(targetDim);
    const size_t dim = conceptDimension(targetDim);
    phoenix::multimodal::SemanticUnit unit;
    unit.id = packet.id.empty() ? phoenix::multimodal::generateSemanticId(contentHint) : packet.id;
    unit.modality = semanticModality(packet.modality);
    unit.confidence = packet.payload.empty() ? 0.0f : 1.0f;
    unit.timestampMs = packet.timestampMs;
    unit.metadata["source"] = packet.source;
    unit.metadata["mimeType"] = packet.mimeType;
    unit.metadata["modality"] = phoenix::multimodal::modalityToString(unit.modality);
    unit.modalWeights[phoenix::multimodal::modalityToString(unit.modality)] = 1.0f;

    const auto suppliedConcept = metadataConcept(packet.metadata, dim);
    if (!suppliedConcept.empty()) {
        unit.semanticVector = suppliedConcept;
        unit.metadata["conceptEncoder"] = "world-model";
    } else if (packet.modality == MixedModalModality::Text) {
        unit.content.assign(packet.payload.begin(), packet.payload.end());
        const auto checkpoint = textEncoderCheckpointFromMetadata(packet.metadata);
        auto encoded = transformerTextEncoderConcept(unit.content, dim, checkpoint);
        if (encoded.empty()) {
            unit.semanticVector = tokenEncoderConcept(unit.content, dim);
            unit.metadata["conceptEncoder"] = "token-encoder-adapter";
        } else {
            unit.semanticVector = std::move(encoded);
            unit.metadata["conceptEncoder"] = "transformer-text-encoder";
            unit.metadata["textEncoderCheckpoint"] = checkpoint;
        }
    } else if (packet.modality == MixedModalModality::Image || packet.modality == MixedModalModality::Video) {
        int width = 0, height = 0;
        if (packet.metadata.contains("width") && packet.metadata["width"].is_number()) {
            width = packet.metadata["width"].get<int>();
        }
        if (packet.metadata.contains("height") && packet.metadata["height"].is_number()) {
            height = packet.metadata["height"].get<int>();
        }
        // v10.1 signal-matrix production: the LLaVA/Qwen image tower emits one
        // 4096-d unit query per image patch.  Prefer that per-patch sequence
        // when the external multimodal service is reachable; keep the legacy
        // single-concept video encoder as the fallback.
        phoenix::io::MultimodalImageWorldModel imageTower;
        decltype(imageTower.encode(packet.payload, width, height, packet.mimeType)) imageRows;
        if (matrixDirectEnabled()) {
            imageRows = imageTower.encode(packet.payload, width, height, packet.mimeType);
        }
        if (!imageRows.unitQueries.empty()) {
            unit.unitQuerySequence = std::move(imageRows.unitQueries);
            if (!imageRows.meanUnitQuery.empty()) {
                unit.semanticVector = imageRows.meanUnitQuery;
            } else {
                unit.semanticVector = videoEncoder(dim).encode(packet.payload, width, height, packet.mimeType);
            }
            unit.metadata["conceptEncoder"] = "llava-image-world-model";
            unit.metadata["multimodalBackend"] =
                imageRows.model.empty() ? "llava-image-world-model" : imageRows.model;
            unit.metadata["matrixStatus"] = "direct";
            unit.metadata["matrixRows"] = std::to_string(unit.unitQuerySequence.size());
            unit.metadata["matrixDim"] = std::to_string(unit.unitQuerySequence.front().size());
            std::cout << "[io-matrix] direct image rows rows="
                      << unit.unitQuerySequence.size() << " dim="
                      << unit.unitQuerySequence.front().size() << std::endl;
        } else {
            auto &imageModel = videoEncoder(dim);
            unit.semanticVector = imageModel.encode(packet.payload, width, height, packet.mimeType);
            unit.metadata["conceptEncoder"] = imageVariantFromMetadata(packet.metadata);
            unit.metadata["multimodalBackend"] = imageModel.status().value("backend", std::string("video-encoder"));
            if (unit.semanticVector.empty()) {
                unit.confidence = 0.0f;
                std::string err = imageRows.error.empty()
                    ? imageModel.status().value("error", std::string())
                    : imageRows.error;
                unit.metadata["videoEncoderError"] = err.empty() ? "video encoder returned empty concept vector" : err;
            }
        }
        if (width > 0) unit.metadata["width"] = std::to_string(width);
        if (height > 0) unit.metadata["height"] = std::to_string(height);
    } else if (packet.modality == MixedModalModality::Audio) {
        const int sampleRate = sampleRateFromMetadata(packet.metadata);
        // v10.1 signal-matrix production: Qwen2-Audio emits one 4096-d unit
        // query per 40 ms frame.  Prefer the sequence; fall back to the
        // legacy single-concept audio encoder when the service is absent.
        phoenix::io::MultimodalAudioWorldModel audioTower;
        decltype(audioTower.encode(packet.payload, sampleRate, packet.mimeType)) audioRows;
        if (matrixDirectEnabled()) {
            audioRows = audioTower.encode(packet.payload, sampleRate, packet.mimeType);
        }
        if (!audioRows.unitQueries.empty()) {
            unit.unitQuerySequence = std::move(audioRows.unitQueries);
            if (!audioRows.meanUnitQuery.empty()) {
                unit.semanticVector = audioRows.meanUnitQuery;
            } else {
                unit.semanticVector = audioEncoder(dim).encode(packet.payload, sampleRate, packet.mimeType);
            }
            unit.metadata["conceptEncoder"] = "qwen2-audio-world-model";
            unit.metadata["multimodalBackend"] =
                audioRows.model.empty() ? "qwen2-audio-world-model" : audioRows.model;
            unit.metadata["matrixStatus"] = "direct";
            unit.metadata["matrixRows"] = std::to_string(unit.unitQuerySequence.size());
            unit.metadata["matrixDim"] = std::to_string(unit.unitQuerySequence.front().size());
            std::cout << "[io-matrix] direct audio rows rows="
                      << unit.unitQuerySequence.size() << " dim="
                      << unit.unitQuerySequence.front().size() << std::endl;
        } else {
            auto &speechModel = audioEncoder(dim);
            unit.semanticVector = speechModel.encode(packet.payload, sampleRate, packet.mimeType);
            unit.metadata["conceptEncoder"] = speechVariantFromMetadata(packet.metadata);
            unit.metadata["multimodalBackend"] = speechModel.status().value("backend", std::string("audio-encoder"));
            if (unit.semanticVector.empty()) {
                unit.confidence = 0.0f;
                std::string err = audioRows.error.empty()
                    ? speechModel.status().value("error", std::string())
                    : audioRows.error;
                unit.metadata["multimodalEncodeError"] = err.empty() ? "audio encoder returned empty concept vector" : err;
            }
        }
        /* v10.1 defect-1: an audio packet may carry the ASR transcript and/or
           word spans.  The word spans stay in packet.metadata["asrWords"] (read
           by audio_env_unit_wiring.hpp); the plain transcript is the honest
           fallback when the engine gave no per-word timings, and the
           utterance-level gate reads it from unit.metadata. */
        if (packet.metadata.contains("transcript") &&
            packet.metadata["transcript"].is_string())
            unit.metadata["transcript"] = packet.metadata["transcript"].get<std::string>();
        if (unit.semanticVector.empty()) {
            unit.confidence = 0.0f;
            std::string err = audioEncoder(dim).status().value("error", std::string());
            unit.metadata["multimodalEncodeError"] = err.empty() ? "audio encoder returned empty concept vector" : err;
        }
    } else {
        unit.semanticVector = mediaConcept(packet.payload, dim, 0x53545255U);
        unit.metadata["conceptEncoder"] = "structured-concept-adapter";
    }

    /* v10.1 signal-matrix bridge (io.matrix.enabled, default off).
       The 128-d concept stays the legacy view; the per-patch matrix goes to
       unitQuerySequence out of band (async, bounded queue, fail-open).  A
       cache hit attaches rows immediately; otherwise the job is queued and the
       unit records matrixKey/matrixStatus so downstream readers can pick the
       rows up on a later tick (unit pipeline: unitQueryFromRows). */
    if (unit.unitQuerySequence.empty() && matrixEnabled() &&
        (packet.modality == MixedModalModality::Image ||
         packet.modality == MixedModalModality::Video ||
         packet.modality == MixedModalModality::Audio)) {
        const std::string key = matrixContentKey(packet.modality, packet.payload);
        unit.metadata["matrixKey"] = key;
        std::vector<std::vector<float>> rows;
        int rowDim = 0;
        if (matrixArtifactRows(key, rows, rowDim)) {
            unit.unitQuerySequence = std::move(rows);
            unit.metadata["matrixStatus"] = "ready";
            unit.metadata["matrixRows"] = std::to_string(unit.unitQuerySequence.size());
            unit.metadata["matrixDim"] = std::to_string(rowDim);
            std::cout << "[io-matrix] unit rows attached key=" << key
                      << " modality="
                      << phoenix::multimodal::modalityToString(unit.modality)
                      << " rows=" << unit.unitQuerySequence.size()
                      << " dim=" << rowDim << std::endl;
        } else if (matrixSubmitInternal(packet.modality, packet.payload,
                                        packet.mimeType, key)) {
            unit.metadata["matrixStatus"] = "pending";
        } else {
            unit.metadata["matrixStatus"] = "dropped";
        }
    }

    // Concept-matrix reasoning: residual to nearest prototype decides whether
    // to add a new concept or refine an existing one.  The returned vector is
    // the (possibly corrected) matrix prototype.
    /* v10.1 meme producer v1: attach a FrameMemeSet alongside the matrix.
       Text side = transcript/caption/labels when present; signal side =
       pooled statistics of the just-attached rows.  Both producers are
       flag-gated inside the service (no-op when off). */
    if (phoenix::memetic::memeProducerService().enabled() &&
        !unit.unitQuerySequence.empty()) {
        phoenix::memetic::SignalMatrixView view;
        view.rows = unit.unitQuerySequence;
        view.dim = unit.unitQuerySequence.front().size();
        view.modality = phoenix::multimodal::modalityToString(unit.modality);
        view.timeMs = static_cast<std::int64_t>(unit.timestampMs);
        phoenix::memetic::TextCompanion text;
        text.prompt = unit.content;
        auto meta = [&](const char *k) {
            auto it = unit.metadata.find(k);
            return it == unit.metadata.end() ? std::string() : it->second;
        };
        text.transcript = meta("transcript");
        text.caption = meta("caption");
        text.labels = meta("labels");
        text.sourceConfidence = unit.confidence > 0.0f ? unit.confidence : 1.0;
        bool usedText = false;
        bool usedSignal = false;
        auto set = phoenix::memetic::memeProducerService().produce(
            view, text, &usedText, &usedSignal);
        if (!set.empty()) unit.memeSet = std::move(set);
    }

    /* v10.1 audio environment-sound decomposer (io.decomp.audioEnv.enabled,
       default OFF).  OUR decomposer, contract-exact per 40 ms: audio payload ->
       per-frame [F,4096] signal rows + `meme_env_*` hits fused into
       unit.memeSet, plus word gating by the env stream
       (doc/v10.1/audio_signal_matrix.md §A.7 limitation 3).
       Precedence/fail-open rules live in audio_env_unit_wiring.hpp, which the
       isolated probe exercises on the same eval clips. */
    if (packet.modality == MixedModalModality::Audio && !packet.payload.empty() &&
        phoenix::io::decomp::audioenv::audioEnvEnabled()) {
        std::string asrWordsJson;
        auto wordsIt = packet.metadata.find("asrWords");
        if (wordsIt != packet.metadata.end()) {
            /* nlohmann object iterators dereference to the value itself */
            asrWordsJson = wordsIt->is_string() ? wordsIt->get<std::string>()
                                                : wordsIt->dump();
        }
        const bool attached = phoenix::io::decomp::audioenv::applyAudioEnvToUnit(
            unit, packet.payload, packet.mimeType, asrWordsJson);
        auto envMeta = [&](const char *k) -> std::string {
            auto it = unit.metadata.find(k);
            return it == unit.metadata.end() ? std::string("-") : it->second;
        };
        std::cout << "[io-decomp] audio env unit attached="
                  << (attached ? "true" : "false") << " rows="
                  << unit.unitQuerySequence.size() << " hits="
                  << unit.memeSet.hits.size() << " gate="
                  << envMeta("envWordsKept") << "/" << envMeta("envWordsIn")
                  << std::endl;
    }

    auto matrixResult = gConceptMatrix.addOrUpdate(unit, false);
    unit.semanticVector = std::move(matrixResult.unit.semanticVector);
    unit.metadata["conceptMatrixResidual"] = std::to_string(matrixResult.residual);
    unit.metadata["conceptMatrixAction"] = matrixResult.action;

    return unit;
}

/**
 * @brief Pre-train the audio world model and the shared concept matrix.
 *
 * Encodes the audio clip with the external Qwen2-Audio service, encodes the
 * transcript with the transformer text encoder, and stores both as associated
 * concepts in the persistent concept matrix.
 */
bool MixedModalConceptBridge::pretrainSpeech(const MixedModalPacket &audio,
                                             const std::string &transcript,
                                             size_t targetDim) {
    recordRequestedTargetDim(targetDim);
    if (audio.modality != MixedModalModality::Audio || audio.payload.empty() || transcript.empty()) return false;
    const size_t dim = conceptDimension(targetDim);
    const int sampleRate = sampleRateFromMetadata(audio.metadata);
    auto &model = audioEncoder(dim);
    auto encoded = model.encode(audio.payload, sampleRate, audio.mimeType);
    if (encoded.empty()) return false;

    const auto correlationId = phoenix::multimodal::generateSemanticId(transcript);
    phoenix::multimodal::SemanticUnit audioUnit;
    audioUnit.id = audio.id.empty() ? correlationId + "-audio" : audio.id;
    audioUnit.modality = phoenix::multimodal::Modality::Audio;
    audioUnit.semanticVector = std::move(encoded);
    audioUnit.confidence = 1.0f;
    audioUnit.timestampMs = audio.timestampMs;
    audioUnit.metadata["source"] = audio.source;
    audioUnit.metadata["mimeType"] = audio.mimeType;
    audioUnit.metadata["conceptEncoder"] = speechVariantFromMetadata(audio.metadata);
    audioUnit.metadata["multimodalBackend"] = model.status().value("backend", std::string("audio-encoder"));
    audioUnit.metadata["transcript"] = transcript;
    audioUnit.associationIds.push_back(correlationId);
    gConceptMatrix.addOrUpdate(audioUnit, true);

    const auto textConcept = transformerTextEncoderConcept(transcript, dim, kDefaultTextEncoderCheckpoint);
    if (!textConcept.empty()) {
        phoenix::multimodal::SemanticUnit textUnit;
        textUnit.id = correlationId + "-text";
        textUnit.modality = phoenix::multimodal::Modality::Text;
        textUnit.semanticVector = textConcept;
        textUnit.content = transcript;
        textUnit.confidence = 1.0f;
        textUnit.timestampMs = audio.timestampMs;
        textUnit.metadata["source"] = "transcript";
        textUnit.metadata["conceptEncoder"] = "transformer-text-encoder";
        textUnit.associationIds.push_back(correlationId);
        gConceptMatrix.addOrUpdate(textUnit, true);
    }

    return true;
}

/**
 * @brief Pre-train the image world model and the shared concept matrix.
 *
 * Encodes the image with the external LLaVA service, optionally encodes the
 * caption with the transformer text encoder, and stores both as associated
 * concepts in the persistent concept matrix.
 */
bool MixedModalConceptBridge::pretrainImage(const MixedModalPacket &image,
                                            const std::string &caption,
                                            size_t targetDim) {
    recordRequestedTargetDim(targetDim);
    if ((image.modality != MixedModalModality::Image && image.modality != MixedModalModality::Video) ||
        image.payload.empty())
        return false;
    const size_t dim = conceptDimension(targetDim);
    int width = 0, height = 0;
    if (image.metadata.contains("width") && image.metadata["width"].is_number()) {
        width = image.metadata["width"].get<int>();
    }
    if (image.metadata.contains("height") && image.metadata["height"].is_number()) {
        height = image.metadata["height"].get<int>();
    }
    auto &model = videoEncoder(dim);
    auto encoded = model.encode(image.payload, width, height, image.mimeType);
    if (encoded.empty()) return false;

    const auto correlationId = phoenix::multimodal::generateSemanticId(caption);
    phoenix::multimodal::SemanticUnit imageUnit;
    imageUnit.id = image.id.empty() ? (caption.empty() ? phoenix::multimodal::generateSemanticId()
                                                       : correlationId + "-image")
                                    : image.id;
    imageUnit.modality = phoenix::multimodal::Modality::Image;
    imageUnit.semanticVector = std::move(encoded);
    imageUnit.confidence = 1.0f;
    imageUnit.timestampMs = image.timestampMs;
    imageUnit.metadata["source"] = image.source;
    imageUnit.metadata["mimeType"] = image.mimeType;
    if (width > 0) imageUnit.metadata["width"] = std::to_string(width);
    if (height > 0) imageUnit.metadata["height"] = std::to_string(height);
    imageUnit.metadata["conceptEncoder"] = imageVariantFromMetadata(image.metadata);
    imageUnit.metadata["multimodalBackend"] = model.status().value("backend", std::string("video-encoder"));
    if (!caption.empty()) {
        imageUnit.metadata["caption"] = caption;
        imageUnit.associationIds.push_back(correlationId);
    }
    gConceptMatrix.addOrUpdate(imageUnit, true);

    if (!caption.empty()) {
        const auto textConcept = transformerTextEncoderConcept(caption, dim, kDefaultTextEncoderCheckpoint);
        if (!textConcept.empty()) {
            phoenix::multimodal::SemanticUnit textUnit;
            textUnit.id = correlationId + "-text";
            textUnit.modality = phoenix::multimodal::Modality::Text;
            textUnit.semanticVector = textConcept;
            textUnit.content = caption;
            textUnit.confidence = 1.0f;
            textUnit.timestampMs = image.timestampMs;
            textUnit.metadata["source"] = "caption";
            textUnit.metadata["conceptEncoder"] = "transformer-text-encoder";
            textUnit.associationIds.push_back(correlationId);
            gConceptMatrix.addOrUpdate(textUnit, true);
        }
    }

    return true;
}

/** Reset all persistent concept state. */
void MixedModalConceptBridge::reset() {
    gConceptMatrix.clear();
}

/**
 * @brief Adapt an abstract SemanticUnit back into an external MixedModalPacket.
 *
 * For text the original content bytes are emitted directly.  For image and video
 * the external LLaVA-based decoder is used.  For audio the external Qwen2-Audio
 * decoder is used.  For all other modalities a JSON concept payload is produced
 * and marked with requiresModalityDecoder so the downstream modality-specific
 * renderer can materialise the entity.
 */
MixedModalPacket MixedModalConceptBridge::decode(const phoenix::multimodal::SemanticUnit &unit,
                                                   MixedModalModality target,
                                                   const std::string &source) {
    MixedModalPacket packet;
    packet.id = unit.id;
    packet.modality = target;
    packet.source = source;
    if (target == MixedModalModality::Text) {
        packet.mimeType = "text/plain; charset=utf-8";
        packet.payload.assign(unit.content.begin(), unit.content.end());
    } else if (target == MixedModalModality::Image || target == MixedModalModality::Video) {
        int width = 224, height = 224;
        auto wit = unit.metadata.find("width");
        if (wit != unit.metadata.end() && !wit->second.empty()) {
            try {
                width = std::stoi(wit->second);
            } catch (...) {
                width = 224;
            }
        }
        auto hit = unit.metadata.find("height");
        if (hit != unit.metadata.end() && !hit->second.empty()) {
            try {
                height = std::stoi(hit->second);
            } catch (...) {
                height = 224;
            }
        }
        auto &model = videoDecoder(unit.semanticVector.size());
        packet.payload = model.decode(unit.semanticVector, "image/png");
        packet.mimeType = "image/png";
        packet.metadata["multimodalBackend"] = model.status().value("backend", std::string("video-decoder"));
        if (packet.payload.empty()) {
            std::string err = model.status().value("error", std::string());
            packet.metadata["videoDecodeError"] = err.empty() ? "video decoder returned empty payload" : err;
        }
        packet.metadata["sourceModality"] = phoenix::multimodal::modalityToString(unit.modality);
        packet.metadata["conceptVector"] = unit.semanticVector;
    } else if (target == MixedModalModality::Audio) {
        size_t lengthHint = 0;
        auto it = unit.metadata.find("lengthHint");
        if (it != unit.metadata.end() && !it->second.empty()) {
            try {
                lengthHint = static_cast<size_t>(std::stoull(it->second));
            } catch (...) {
                lengthHint = 0;
            }
        }
        auto &model = audioDecoder(unit.semanticVector.size());
        packet.payload = model.decode(unit.semanticVector, "audio/pcm", lengthHint);
        packet.mimeType = "audio/pcm";
        packet.metadata["multimodalBackend"] = model.status().value("backend", std::string("audio-decoder"));
        if (packet.payload.empty()) {
            std::string err = model.status().value("error", std::string());
            packet.metadata["audioDecodeError"] = err.empty() ? "audio decoder returned empty payload" : err;
        }
        packet.metadata["sourceModality"] = phoenix::multimodal::modalityToString(unit.modality);
        packet.metadata["conceptVector"] = unit.semanticVector;
    } else {
        packet.mimeType = "application/json";
        nlohmann::json conceptPayload{{"semanticVector", unit.semanticVector},
                                      {"sourceModality", phoenix::multimodal::modalityToString(unit.modality)},
                                      {"content", unit.content}};
        const auto serialized = conceptPayload.dump();
        packet.payload.assign(serialized.begin(), serialized.end());
        packet.metadata["requiresModalityDecoder"] = true;
    }
    return packet;
}

/**
 * @brief Report the state of the multimodal video/audio world models,
 *        the text encoder, and the shared concept matrix.
 */
nlohmann::json MixedModalConceptBridge::status() {
    nlohmann::json j;
    try {
        auto imgStatus = videoEncoder(gLastRequestedTargetDim.load(std::memory_order_relaxed)).status();
        if (!imgStatus.contains("dimension") && imgStatus.contains("targetDim")) {
            imgStatus["dimension"] = imgStatus["targetDim"];
        }
        j["videoWorldModel"] = std::move(imgStatus);
    } catch (...) {
        j["videoWorldModel"] = {{"error", "video world model not available"}};
    }
    try {
        auto spkStatus = audioEncoder(gLastRequestedTargetDim.load(std::memory_order_relaxed)).status();
        if (!spkStatus.contains("dimension") && spkStatus.contains("targetDim")) {
            spkStatus["dimension"] = spkStatus["targetDim"];
        }
        j["audioWorldModel"] = std::move(spkStatus);
    } catch (...) {
        j["audioWorldModel"] = {{"error", "audio world model not available"}};
    }
    j["textEncoder"] = textEncoderStatus();
    j["conceptMatrix"] = gConceptMatrix.status();
    /* v10.1: signal-matrix bridge queue/worker counters (flag-gated). */
    j["signalMatrix"] = matrixProducerStatus();
    j["matrixService"] = MatrixServiceClient::instance().status();
    return j;
}

/**
 * @brief Convenience dispatcher: packet -> concept bridge -> SemanticUnit.
 */
phoenix::multimodal::SemanticUnit MixedModalPacket::toSemanticUnit(size_t targetDim,
                                                                   const std::string &contentHint) const {
    return MixedModalConceptBridge::encode(*this, targetDim, contentHint);
}

void MixedModalInputBuffer::push(MixedModalPacket packet) {
    if (packet.timestampMs == 0) {
        packet.timestampMs = static_cast<uint64_t>(
            std::chrono::duration_cast<std::chrono::milliseconds>(
                std::chrono::system_clock::now().time_since_epoch()).count());
    }
    std::lock_guard<std::mutex> lock(mutex_);
    buffer_.push_back(std::move(packet));
}

std::vector<MixedModalPacket> MixedModalInputBuffer::flush() {
    std::lock_guard<std::mutex> lock(mutex_);
    std::vector<MixedModalPacket> out;
    out.swap(buffer_);
    return out;
}

bool MixedModalInputBuffer::empty() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return buffer_.empty();
}

size_t MixedModalInputBuffer::size() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return buffer_.size();
}

nlohmann::json MixedModalInputBuffer::toJson() const {
    std::lock_guard<std::mutex> lock(mutex_);
    nlohmann::json arr = nlohmann::json::array();
    for (const auto &p : buffer_) arr.push_back(p.toJson());
    return arr;
}

void MixedModalOutputQueue::push(MixedModalPacket packet) {
    if (packet.timestampMs == 0) {
        packet.timestampMs = static_cast<uint64_t>(
            std::chrono::duration_cast<std::chrono::milliseconds>(
                std::chrono::system_clock::now().time_since_epoch()).count());
    }
    std::lock_guard<std::mutex> lock(mutex_);
    queue_.push_back(std::move(packet));
}

std::vector<MixedModalPacket> MixedModalOutputQueue::drain(size_t max) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (max == 0 || max >= queue_.size()) {
        std::vector<MixedModalPacket> out;
        out.swap(queue_);
        return out;
    }
    std::vector<MixedModalPacket> out(queue_.begin(), queue_.begin() + max);
    queue_.erase(queue_.begin(), queue_.begin() + max);
    return out;
}

bool MixedModalOutputQueue::empty() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return queue_.empty();
}

size_t MixedModalOutputQueue::size() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return queue_.size();
}

nlohmann::json MixedModalOutputQueue::toJson() const {
    std::lock_guard<std::mutex> lock(mutex_);
    nlohmann::json arr = nlohmann::json::array();
    for (const auto &p : queue_) arr.push_back(p.toJson());
    return arr;
}

void MixedModalChannelRegistry::registerSource(const std::string &name, const std::string &mimeType) {
    std::lock_guard<std::mutex> lock(mutex_);
    sources_[name] = mimeType;
}

std::vector<std::string> MixedModalChannelRegistry::sources() const {
    std::lock_guard<std::mutex> lock(mutex_);
    std::vector<std::string> out;
    out.reserve(sources_.size());
    for (const auto &kv : sources_) out.push_back(kv.first);
    return out;
}

nlohmann::json MixedModalChannelRegistry::toJson() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return sources_;
}

}  // namespace io
}  // namespace phoenix
