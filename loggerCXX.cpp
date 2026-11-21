/* loggerCXX.cpp - Logger implementation */

#include "loggerCXXH.hpp"
#include "logging_policy.hpp"
#include "phoenix_config.hpp"

#include <chrono>
#include <cstdlib>
#include <iomanip>
#include <sstream>
#include <cctype>

#ifdef _WIN32
#include <windows.h>
#include <psapi.h>
#ifdef ERROR
#undef ERROR
#endif
#else
#include <unistd.h>
#include <fstream>
#endif

LoggerCXX &LoggerCXX::instance()
{
    static LoggerCXX inst;
    return inst;
}

namespace
{
std::uint64_t steadyNowMs()
{
    using namespace std::chrono;
    return static_cast<std::uint64_t>(
        duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count());
}
} // namespace

LoggerCXX::~LoggerCXX()
{
    /* v10.4 de-locking: stop/drain the async writer BEFORE closing the file. */
    stopAsyncWriter();
    stopMemorySamplerLocked();
    std::lock_guard<std::mutex> lock(mu_);
    if (out_.is_open())
        out_.close();
    if (verboseOut_.is_open())
        verboseOut_.close();
}

bool LoggerCXX::shouldLog(Type type) const
{
    if (!initialized_ || mode_ == Mode::Off)
        return false;
    if (mode_ == Mode::Debug)
        return true;
    return type == Type::FATAL || type == Type::ERROR;
}

void LoggerCXX::initialize(const std::string &mode, const std::filesystem::path &dir)
{
    stopMemorySamplerLocked();
    bool needStart = false;
    {
        std::lock_guard<std::mutex> lock(mu_);
        if (out_.is_open() && dir_ != dir)
            out_.close();
        dir_ = dir;
        std::string m = mode;
        for (auto &c : m)
            c = (char)std::tolower((unsigned char)c);
        if (m == "off" || m == "none" || m == "0")
        {
            mode_ = Mode::Off;
        }
        else if (m == "debug")
        {
            mode_ = Mode::Debug;
        }
        else
        {
            mode_ = Mode::Release;
        }
        int interval = phoenix::resolveConfig<int>("logger.memoryIntervalSec", 0, "AI_LOG_MEMORY_INTERVAL_SEC");
        if (interval < 0)
            interval = 0;
        memoryIntervalSec_ = interval;
        /* v10.2 log rotation: the debug log used to grow without bound (37.8 GB
           observed).  Cap it (config logging.debugMaxMB, env override
           AI_LOGGING_DEBUG_MAX_MB, default 512 MB); rotate to "<file>.1" and
           keep one old file.  cap 0 disables rotation (legacy behaviour). */
        int capMb = phoenix::resolveConfig<int>("logging.debugMaxMB", 512, "AI_LOGGING_DEBUG_MAX_MB");
        if (capMb < 0)
            capMb = 0;
        maxBytes_ = static_cast<std::uint64_t>(capMb) * 1024ULL * 1024ULL;
        /* v10.4 volume policy (see logging_policy.hpp):
             logging.debugSampleRate   (default 1.0)  deterministic decimation
             logging.verboseTags       (default: kv/db-infer/io-matrix/... lines)
             logging.verboseSampleRate (default 0.1)  decimation inside .verbose
             logging.verboseMaxMB      (default 256)  cap for the .verbose sink
           Crash-relevant types (FATAL/ERROR/WARNING/SECURITY) are never
           sampled or demoted. */
        const double debugRate = phoenix::resolveConfig<double>(
            "logging.debugSampleRate", phoenix::logging::defaultDebugSampleRate(),
            "AI_LOGGING_DEBUG_SAMPLE_RATE");
        debugSampleRate_ = phoenix::logging::clampSampleRate(debugRate);
        const double verboseRate = phoenix::resolveConfig<double>(
            "logging.verboseSampleRate", phoenix::logging::defaultVerboseSampleRate(),
            "AI_LOGGING_VERBOSE_SAMPLE_RATE");
        verboseSampleRate_ = phoenix::logging::clampSampleRate(verboseRate);
        verboseTags_ = phoenix::resolveConfig<std::string>(
            "logging.verboseTags", phoenix::logging::defaultVerboseTags(),
            "AI_LOGGING_VERBOSE_TAGS");
        int verboseCapMb = phoenix::resolveConfig<int>(
            "logging.verboseMaxMB", 256, "AI_LOGGING_VERBOSE_MAX_MB");
        if (verboseCapMb < 0)
            verboseCapMb = 0;
        verboseMaxBytes_ = static_cast<std::uint64_t>(verboseCapMb) * 1024ULL * 1024ULL;
        initialized_ = true;
        needStart = (mode_ == Mode::Debug && memoryIntervalSec_ > 0);
    }
    if (needStart)
    {
        startMemorySamplerLocked();
    }
}

void LoggerCXX::ensureOpen()
{
    if (!initialized_ || mode_ == Mode::Off)
        return;
    if (out_.is_open())
        return;
    std::error_code ec;
    std::filesystem::create_directories(dir_, ec);
    std::string name = (mode_ == Mode::Debug) ? "runtime_debug.log" : "runtime_release.log";
    filePath_ = dir_ / name;
    out_.open(filePath_, std::ios::out | std::ios::app);
    currentBytes_ = 0;
    if (out_.is_open())
    {
        const auto size = std::filesystem::file_size(filePath_, ec);
        if (!ec)
            currentBytes_ = static_cast<std::uint64_t>(size);
        /* Defensive guard (2026-11-21 incident): a legacy child process can hold
           the debug log open with an inherited handle, so rotation-by-rename can
           be blocked forever and the file grows unbounded.  If the file is
           already more than 2x the cap when we open it, rotate immediately
           (cheap metadata rename) or truncate it in place. */
        if (maxBytes_ > 0 && currentBytes_ > 2 * maxBytes_)
        {
            const std::uint64_t before = currentBytes_;
            const bool rotated = rotateLocked();
            writeRotationNoteLocked(
                std::string("[logger] oversized-on-open bytes=") +
                std::to_string(before) + " cap=" + std::to_string(maxBytes_) +
                (rotated ? " rotated=1" : " rotated=0(external-holder-truncated-in-place)"));
        }
    }
}

/* Caller holds mu_.  Move the current log over "<file>.1" (keeping exactly one
 * old file) and reopen a fresh file.  The old .1 is replaced only when the move
 * SUCCEEDS (MoveFileEx REPLACE_EXISTING) - the previous remove-then-rename
 * order deleted forensic evidence whenever an external process held the log.
 * On failure (external holder) truncate the oversized current file in place so
 * it can never grow without bound; returns false for that case. */
bool LoggerCXX::rotateLocked()
{
    if (filePath_.empty())
        return false;
    if (out_.is_open())
        out_.close();
    std::filesystem::path rotated = filePath_;
    rotated += ".1";
    bool ok = false;
#ifdef _WIN32
    ok = MoveFileExA(filePath_.string().c_str(), rotated.string().c_str(),
                     MOVEFILE_REPLACE_EXISTING) != 0;
#else
    std::error_code ec;
    std::filesystem::rename(filePath_, rotated, ec);
    ok = !ec;
#endif
    if (!ok)
    {
        std::error_code truncEc;
        std::filesystem::resize_file(filePath_, 0, truncEc);
    }
    currentBytes_ = 0;
    out_.open(filePath_, std::ios::out | std::ios::app);
    if (out_.is_open())
    {
        std::error_code sizeEc;
        const auto size = std::filesystem::file_size(filePath_, sizeEc);
        if (!sizeEc)
            currentBytes_ = static_cast<std::uint64_t>(size);
    }
    return ok;
}

void LoggerCXX::ensureVerboseOpen()
{
    if (verboseOut_.is_open())
        return;
    std::error_code ec;
    std::filesystem::create_directories(dir_, ec);
    std::string name = (mode_ == Mode::Debug) ? "runtime_debug.verbose.log"
                                              : "runtime_release.verbose.log";
    verbosePath_ = dir_ / name;
    verboseOut_.open(verbosePath_, std::ios::out | std::ios::app);
    verboseBytes_ = 0;
    if (verboseOut_.is_open())
    {
        const auto size = std::filesystem::file_size(verbosePath_, ec);
        if (!ec)
            verboseBytes_ = static_cast<std::uint64_t>(size);
        if (verboseMaxBytes_ > 0 && verboseBytes_ > 2 * verboseMaxBytes_)
            rotateVerboseLocked();
    }
}

void LoggerCXX::rotateVerboseLocked()
{
    if (verbosePath_.empty())
        return;
    if (verboseOut_.is_open())
        verboseOut_.close();
    std::filesystem::path rotated = verbosePath_;
    rotated += ".1";
    bool ok = false;
#ifdef _WIN32
    ok = MoveFileExA(verbosePath_.string().c_str(), rotated.string().c_str(),
                     MOVEFILE_REPLACE_EXISTING) != 0;
#else
    std::error_code ec;
    std::filesystem::rename(verbosePath_, rotated, ec);
    ok = !ec;
#endif
    if (!ok)
    {
        std::error_code truncEc;
        std::filesystem::resize_file(verbosePath_, 0, truncEc);
    }
    verboseBytes_ = 0;
    verboseOut_.open(verbosePath_, std::ios::out | std::ios::app);
}

void LoggerCXX::appendVerboseLocked(const std::string &text)
{
    ensureVerboseOpen();
    if (!verboseOut_.is_open())
        return;
    if (verboseMaxBytes_ > 0 && verboseBytes_ >= verboseMaxBytes_)
        rotateVerboseLocked();
    if (!verboseOut_.is_open())
        return;
    verboseOut_ << text;
    verboseOut_.flush();
    verboseBytes_ += static_cast<std::uint64_t>(text.size());
}

void LoggerCXX::writeRotationNoteLocked(const std::string &note)
{
    if (!out_.is_open())
        return;
    std::ostringstream line;
    line << "[" << levelToString(Type::LOG) << "]"
         << "[type=" << typeToString(Type::LOG) << "]"
         << "[channel=" << channelToString(Type::LOG) << "]"
         << " ts=" << nowIso() << " " << note << "\n";
    const std::string text = line.str();
    out_ << text;
    out_.flush();
    currentBytes_ += static_cast<std::uint64_t>(text.size());
}

std::string LoggerCXX::typeToString(Type type) const
{
    switch (type)
    {
    case Type::FATAL:
        return "FATAL";
    case Type::ERROR:
        return "ERROR";
    case Type::WARNING:
        return "WARNING";
    case Type::LOG:
        return "LOG";
    case Type::MEMORY:
        return "MEMORY";
    case Type::COMPUTE:
        return "COMPUTE";
    case Type::DEBUG:
        return "DEBUG";
    case Type::TEST:
        return "TEST";
    case Type::BENCHMARK:
        return "BENCHMARK";
    case Type::SECURITY:
        return "SECURITY";
    case Type::MONITORING:
        return "MONITORING";
    default:
        return "LOG";
    }
}

std::string LoggerCXX::levelToString(Type type) const
{
    switch (type)
    {
    case Type::FATAL:
        return "FATAL";
    case Type::ERROR:
        return "ERROR";
    case Type::WARNING:
        return "WARNING";
    case Type::LOG:
        return "LOG";
    case Type::DEBUG:
        return "DEBUG";
    default:
        return "INFO";
    }
}

std::string LoggerCXX::channelToString(Type type) const
{
    switch (type)
    {
    case Type::MEMORY:
        return "memory";
    case Type::COMPUTE:
        return "compute";
    case Type::DEBUG:
        return "debug";
    case Type::TEST:
        return "test";
    case Type::BENCHMARK:
        return "benchmark";
    case Type::SECURITY:
        return "security";
    case Type::MONITORING:
        return "monitoring";
    case Type::FATAL:
    case Type::ERROR:
    case Type::WARNING:
    case Type::LOG:
    default:
        return "runtime";
    }
}

std::string LoggerCXX::nowIso() const
{
    auto now = std::chrono::system_clock::now();
    auto t = std::chrono::system_clock::to_time_t(now);
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(now.time_since_epoch()) % 1000;
    std::tm tm{};
#ifdef _WIN32
    gmtime_s(&tm, &t);
#else
    gmtime_r(&t, &tm);
#endif
    char buf[64];
    std::strftime(buf, sizeof(buf), "%Y-%m-%dT%H:%M:%S", &tm);
    std::ostringstream oss;
    oss << buf << '.' << std::setfill('0') << std::setw(3) << ms.count() << 'Z';
    return oss.str();
}

void LoggerCXX::log(Type type, const std::string &value)
{
    if (phoenix::logging::asyncLoggerEnabled())
    {
        asyncEnqueue(type, value);
        return;
    }
    std::lock_guard<std::mutex> lock(mu_);
    if (!shouldLog(type))
        return;
    logUnlocked(type, value);
}

/* ===================== v10.4 de-locking: async logger ====================
 * PHOENIX_DELOCK_V2=1 moves non-crash log lines off the caller's thread:
 *   caller -> bounded queue (small leaf mutex, no file I/O)
 *   one writer thread -> mu_ + logUnlocked (format/sample/write/flush).
 * FATAL/ERROR/WARNING/SECURITY stay synchronous so crash evidence is never
 * lost in the queue.  Queue cap 8192 lines; overflow is counted, not blocked
 * (a stalling logger must never stall a mission tick).
 * AI_LOCK_PROBE=1 prints written/depth/dropped/enqueue-cost every 256 lines.
 * ======================================================================== */
namespace
{
constexpr std::size_t kAsyncLogQueueCap = 8192;
}

void LoggerCXX::asyncEnqueue(Type type, const std::string &value)
{
    if (!shouldLog(type))
        return;
    const bool crashRelevant = (type == Type::FATAL || type == Type::ERROR ||
                                type == Type::WARNING || type == Type::SECURITY);
    if (crashRelevant)
    {
        std::lock_guard<std::mutex> lock(mu_);
        if (!shouldLog(type))
            return;
        logUnlocked(type, value);
        return;
    }
    const auto t0 = std::chrono::steady_clock::now();
    bool wake = false;
    {
        std::lock_guard<std::mutex> qlock(asyncMu_);
        if (!asyncStarted_)
        {
            asyncStarted_ = true;
            asyncStop_.store(false, std::memory_order_release);
            asyncWriter_ = std::thread([this]() { asyncWorkerLoop(); });
        }
        if (asyncQueue_.size() >= kAsyncLogQueueCap)
        {
            asyncDropped_.fetch_add(1, std::memory_order_relaxed);
            return;
        }
        asyncQueue_.emplace_back(type, value);
        const std::uint64_t depth = asyncQueue_.size();
        std::uint64_t cur = asyncMaxDepth_.load(std::memory_order_relaxed);
        while (depth > cur &&
               !asyncMaxDepth_.compare_exchange_weak(cur, depth,
                                                    std::memory_order_relaxed))
        {
        }
        wake = true;
    }
    const auto t1 = std::chrono::steady_clock::now();
    asyncQueueWaitNs_.fetch_add(
        static_cast<std::uint64_t>(
            std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count()),
        std::memory_order_relaxed);
    asyncEnqueued_.fetch_add(1, std::memory_order_relaxed);
    if (wake)
        asyncCv_.notify_one();
}

void LoggerCXX::asyncWorkerLoop()
{
    std::pair<Type, std::string> item;
    std::uint64_t written = 0;
    for (;;)
    {
        {
            std::unique_lock<std::mutex> lk(asyncMu_);
            asyncCv_.wait(lk, [this]() {
                return asyncStop_.load(std::memory_order_acquire) ||
                       !asyncQueue_.empty();
            });
            if (asyncStop_.load(std::memory_order_acquire) && asyncQueue_.empty())
                break;
            item = std::move(asyncQueue_.front());
            asyncQueue_.pop_front();
        }
        {
            std::lock_guard<std::mutex> lock(mu_);
            if (shouldLog(item.first))
                logUnlocked(item.first, item.second);
        }
        ++written;
        if (phoenix::logging::loggerLockProbeEnabled() && written % 256 == 0)
        {
            const std::uint64_t enq = asyncEnqueued_.load(std::memory_order_relaxed);
            std::fprintf(stderr,
                         "[delock-probe] async_log written=%llu enqueued=%llu "
                         "max_depth=%llu dropped=%llu avg_enqueue_us=%.2f\n",
                         (unsigned long long)written, (unsigned long long)enq,
                         (unsigned long long)asyncMaxDepth_.load(std::memory_order_relaxed),
                         (unsigned long long)asyncDropped_.load(std::memory_order_relaxed),
                         enq ? (double)asyncQueueWaitNs_.load(std::memory_order_relaxed) /
                                   (double)enq / 1000.0
                             : 0.0);
            std::fflush(stderr);
        }
    }
}

void LoggerCXX::stopAsyncWriter()
{
    {
        std::lock_guard<std::mutex> lk(asyncMu_);
        if (!asyncStarted_)
            return;
        asyncStop_.store(true, std::memory_order_release);
    }
    asyncCv_.notify_all();
    if (asyncWriter_.joinable())
        asyncWriter_.join();
    {
        std::lock_guard<std::mutex> lk(asyncMu_);
        asyncStarted_ = false;
        asyncStop_.store(false, std::memory_order_release);
        asyncQueue_.clear();
    }
}

std::string LoggerCXX::buildMemorySample() const
{
    std::ostringstream oss;
#ifdef _WIN32
    PROCESS_MEMORY_COUNTERS_EX pmc{};
    if (GetProcessMemoryInfo(GetCurrentProcess(), (PROCESS_MEMORY_COUNTERS *)&pmc, sizeof(pmc)))
    {
        oss << "rss=" << (int64_t)pmc.WorkingSetSize
            << " private=" << (int64_t)pmc.PrivateUsage
            << " peak=" << (int64_t)pmc.PeakWorkingSetSize;
    }
    else
    {
        oss << "rss=0 private=0 peak=0";
    }
#else
    long pageSize = sysconf(_SC_PAGESIZE);
    std::ifstream statm("/proc/self/statm");
    long size = 0;
    long resident = 0;
    if (statm >> size >> resident)
    {
        int64_t rss = (int64_t)resident * pageSize;
        int64_t virt = (int64_t)size * pageSize;
        oss << "rss=" << rss << " virtual=" << virt;
    }
    else
    {
        oss << "rss=0 virtual=0";
    }
#endif
    return oss.str();
}

void LoggerCXX::shutdown()
{
    stopAsyncWriter();
    stopMemorySamplerLocked();
    {
        std::lock_guard<std::mutex> lock(mu_);
        if (out_.is_open())
            out_.close();
        if (verboseOut_.is_open())
            verboseOut_.close();
        initialized_ = false;
        mode_ = Mode::Off;
        dir_.clear();
        filePath_.clear();
        verbosePath_.clear();
    }
}

void LoggerCXX::startMemorySamplerLocked()
{
    if (memorySamplerRunning_)
        return;
    if (!initialized_ || mode_ != Mode::Debug || memoryIntervalSec_ <= 0)
        return;
    memorySamplerRunning_ = true;
    memorySampler_ = std::thread([this]()
                                 {
        while (memorySamplerRunning_) {
            std::this_thread::sleep_for(std::chrono::seconds(memoryIntervalSec_));
            if (!memorySamplerRunning_) break;
            std::lock_guard<std::mutex> lock(mu_);
            if (!shouldLog(Type::MEMORY)) continue;
            logUnlocked(Type::MEMORY, buildMemorySample());
        } });
}

void LoggerCXX::stopMemorySamplerLocked()
{
    memorySamplerRunning_ = false;
    if (memorySampler_.joinable())
    {
        memorySampler_.join();
    }
}

void LoggerCXX::logUnlocked(Type type, const std::string &value)
{
    ensureOpen();
    if (!out_.is_open())
        return;
    /* Build the line first so the size accounting is exact without another
       stat() per write, then rotate before appending if the cap is reached.
       Rotation is a same-directory rename, done under mu_ (leaf lock: no other
       lock is acquired while holding it, so no inversion). */
    std::ostringstream line;
    line << "[" << levelToString(type) << "]"
         << "[type=" << typeToString(type) << "]"
         << "[channel=" << channelToString(type) << "]"
         << " ts=" << nowIso() << " " << value << "\n";
    const std::string text = line.str();

    /* v10.4 volume policy.  Crash-relevant types are sacred: never sampled,
       never demoted.  Everything else is either demoted to the .verbose sink
       (high-frequency tags) or optionally decimated by logging.debugSampleRate. */
    const bool crashRelevant = (type == Type::FATAL || type == Type::ERROR ||
                                type == Type::WARNING || type == Type::SECURITY);
    if (!crashRelevant && !verboseTags_.empty() &&
        phoenix::logging::matchesVerboseTag(value, verboseTags_)) {
        ++verboseSeq_;
        if (!phoenix::logging::shouldEmitSample(verboseSeq_, verboseSampleRate_))
            return;
        appendVerboseLocked(text);
        return;
    }
    if (!crashRelevant) {
        ++debugSeq_;
        if (!phoenix::logging::shouldEmitSample(debugSeq_, debugSampleRate_))
            return;
    }

    if (phoenix::logging::shouldRotateDebugLog(currentBytes_, maxBytes_))
    {
        /* Throttle retries when an external process holds the log: rotation and
           truncation can both be blocked, and attempting every write would burn
           CPU and spam the file.  The oversized guard still forces an attempt
           when the file drifts past 2x cap. */
        const std::uint64_t nowMs = steadyNowMs();
        const bool oversized = maxBytes_ > 0 && currentBytes_ > 2 * maxBytes_;
        if (nowMs >= rotationRetryAtMs_ || oversized)
        {
            const std::uint64_t before = currentBytes_;
            const bool rotated = rotateLocked();
            if (!out_.is_open())
                return;
            if (rotated)
            {
                writeRotationNoteLocked(
                    std::string("[logger] rotate ok bytes=") +
                    std::to_string(before) + " cap=" + std::to_string(maxBytes_) +
                    " file=" + filePath_.filename().string());
                rotationRetryAtMs_ = 0;
            }
            else
            {
                writeRotationNoteLocked(
                    std::string("[logger] rotate failed bytes=") +
                    std::to_string(before) + " cap=" + std::to_string(maxBytes_) +
                    " reason=external-holder-keep-old-.1 truncate=" +
                    (currentBytes_ == 0 ? "ok" : "blocked"));
                rotationRetryAtMs_ = nowMs + 10000;
            }
        }
    }
    out_ << text;
    out_.flush();
    currentBytes_ += static_cast<std::uint64_t>(text.size());
}
