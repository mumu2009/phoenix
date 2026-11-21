/* loggerCXXH.hpp - C++ logging system with memory sampling */

#pragma once

#include <filesystem>
#include <fstream>
#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <cstdlib>
#include <deque>
#include <mutex>
#include <string>
#include <thread>
#include <utility>

#ifdef ERROR
#undef ERROR
#endif

namespace phoenix
{
namespace logging
{

/** Pure rotation policy for the debug log (unit-testable, no I/O).
 *
 *  Returns true when the log file has reached `maxBytes` and the writer should
 *  rotate it to "<file>.1" before appending the next line.  A cap of 0 keeps
 *  the historical unbounded behaviour (rotation disabled).  The comparison is
 *  deliberately overflow-free (it does not add current + incoming).
 */
inline bool shouldRotateDebugLog(std::uint64_t currentBytes,
                                 std::uint64_t maxBytes)
{
    return maxBytes > 0 && currentBytes >= maxBytes;
}

/** True when PHOENIX_DELOCK_V2 selects the asynchronous logger path.
 *  FATAL/ERROR/WARNING/SECURITY lines stay synchronous (crash evidence must
 *  not be lost), everything else goes through the queue. */
inline bool asyncLoggerEnabled()
{
    static const bool on = []() {
        const char *e = std::getenv("PHOENIX_DELOCK_V2");
        if (!e || !*e) return false;
        const std::string v(e);
        return !(v == "0" || v == "false" || v == "FALSE" || v == "no");
    }();
    return on;
}

inline bool loggerLockProbeEnabled()
{
    static const bool on = []() {
        const char *e = std::getenv("AI_LOCK_PROBE");
        return e && *e && std::string(e) != "0";
    }();
    return on;
}

} // namespace logging
} // namespace phoenix

/* C++ logging system with multiple log types and memory sampling */
class LoggerCXX {
public:
    enum class Mode {
        Off,        /* Logging disabled */
        Release,    /* Release mode logging */
        Debug       /* Debug mode logging */
    };

    enum class Type {
        FATAL,      /* Fatal errors */
        ERROR,      /* General errors */
        WARNING,    /* Warnings */
        LOG,        /* General log messages */
        MEMORY,     /* Memory-related logs */
        COMPUTE,    /* Compute-related logs */
        DEBUG,      /* Debug messages */
        TEST,       /* Test-related logs */
        BENCHMARK,  /* Benchmark logs */
        SECURITY,   /* Security-related logs */
        MONITORING  /* Monitoring logs */
    };

    static LoggerCXX &instance(); /* Get singleton instance */

    void initialize(const std::string &mode, const std::filesystem::path &dir); /* Initialize logger */
    Mode mode() const { return mode_; } /* Get current mode */
    bool enabled() const { return mode_ != Mode::Off; } /* Check if logging enabled */
    bool shouldLog(Type type) const; /* Check if type should be logged */

    void log(Type type, const std::string &value); /* Log a message */

    void shutdown(); /* Stop sampler, close file, and reset logger for test cleanup */

    ~LoggerCXX();

private:
    LoggerCXX() = default;
    std::string typeToString(Type type) const; /* Convert type to string */
    std::string levelToString(Type type) const; /* Convert type to log level */
    std::string channelToString(Type type) const; /* Convert type to channel name */
    std::string nowIso() const; /* Get current ISO timestamp */
    std::string buildMemorySample() const; /* Build memory sample string */
    void ensureOpen(); /* Ensure log file is open */
    void ensureVerboseOpen(); /* Ensure the demoted-lines sink is open (caller holds mu_) */
    bool rotateLocked(); /* Rotate to "<file>.1" (caller holds mu_); false = external holder blocks it */
    void rotateVerboseLocked(); /* Rotate "<file>.verbose.log" to ".1" */
    void appendVerboseLocked(const std::string &text); /* Append to the demoted sink (mutex held) */
    void writeRotationNoteLocked(const std::string &note); /* Raw [logger] line into the current file */
    void startMemorySamplerLocked(); /* Start memory sampler thread */
    void stopMemorySamplerLocked(); /* Stop memory sampler thread */
    void logUnlocked(Type type, const std::string &value); /* Log without lock */
    /* v10.4 de-locking: asynchronous logger path (PHOENIX_DELOCK_V2=1).
       The caller only copies (type, text) into a bounded queue; a single
       writer thread owns the file/rotation lock.  FATAL/ERROR/WARNING/
       SECURITY stay synchronous so crash evidence is never queued away. */
    void asyncEnqueue(Type type, const std::string &value);
    void asyncWorkerLoop(); /* writer thread: drain queue -> logUnlocked */
    void stopAsyncWriter(); /* set stop, wake, join, clear queue */

    std::mutex mu_;                    /* Mutex for thread safety */
    std::mutex asyncMu_;               /* Guards the async queue only (leaf) */
    std::condition_variable asyncCv_;  /* Wakes the async writer */
    std::deque<std::pair<Type, std::string>> asyncQueue_;
    std::thread asyncWriter_;
    std::atomic<bool> asyncStop_{false};
    bool asyncStarted_{false};         /* guarded by asyncMu_ */
    std::atomic<std::uint64_t> asyncDropped_{0};
    std::atomic<std::uint64_t> asyncEnqueued_{0};
    std::atomic<std::uint64_t> asyncMaxDepth_{0};
    std::atomic<std::uint64_t> asyncQueueWaitNs_{0}; /* caller enqueue cost */
    std::filesystem::path dir_;         /* Log directory */
    std::filesystem::path filePath_;    /* Log file path */
    std::ofstream out_;                 /* Output file stream */
    /* v10.4 volume policy: high-frequency tags are demoted to a separate
       .verbose sink, crash-relevant types are never sampled. */
    std::ofstream verboseOut_;          /* Demoted-lines sink */
    std::filesystem::path verbosePath_; /* "<file>.verbose.log" */
    std::uint64_t verboseBytes_{0};     /* Approximate size of the verbose sink */
    std::uint64_t verboseMaxBytes_{256ULL * 1024ULL * 1024ULL}; /* its rotation cap */
    double debugSampleRate_{1.0};       /* logging.debugSampleRate */
    double verboseSampleRate_{0.1};     /* logging.verboseSampleRate */
    std::string verboseTags_;           /* logging.verboseTags (comma list) */
    std::uint64_t debugSeq_{0};         /* deterministic sampler counter (main sink) */
    std::uint64_t verboseSeq_{0};       /* deterministic sampler counter (verbose sink) */
    Mode mode_{Mode::Release};          /* Current logging mode */
    bool initialized_{false};           /* Initialization flag */
    int memoryIntervalSec_{0};         /* Memory sampling interval in seconds (0 = disabled by default) */
    std::uint64_t maxBytes_{512ULL * 1024ULL * 1024ULL}; /* Rotation cap; 0 = off */
    std::uint64_t currentBytes_{0};    /* Approximate size of the open log file */
    std::uint64_t rotationRetryAtMs_{0}; /* Throttle when an external process holds the log */
    std::atomic<bool> memorySamplerRunning_{false}; /* Memory sampler running flag */
    std::thread memorySampler_;         /* Memory sampler thread */
};
