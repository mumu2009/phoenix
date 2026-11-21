/* mission_workspace.hpp - sandboxed file-IO channel for the mission worker

   The mission worker (and the Mission console) gets a REAL file workspace:
   the agent drafts a minimal version of its deliverable, then iteratively
   reads / rewrites / expands files instead of appending forever.
   All operations are sandboxed to <workspaceRoot>/<missionId>/ - no path
   traversal, no absolute paths, per-file size cap.
*/
#pragma once

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cctype>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <functional>
#include <memory>
#include <mutex>
#include <shared_mutex>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

#include <nlohmann/json.hpp>

#include "mission_reply_parse.hpp"
#include "subprocess.hpp"

namespace phoenix {
namespace mission {

namespace fs = std::filesystem;

/* v10.4 de-locking flags.  Declared BEFORE workspaceExecute so the append
 * fast path can consult the flag; the L1 cache block further down reuses the
 * same helpers.  PHOENIX_DELOCK_V2=1 enables both new paths in one binary so
 * the isolated before/after burst can compare flag-off vs flag-on. */
namespace ws_flags {
inline bool envFlag(const char *name) {
    const char *e = std::getenv(name);
    if (!e || !*e) return false;
    const std::string v(e);
    return !(v == "0" || v == "false" || v == "FALSE" || v == "no");
}
inline bool delockV2() {
    static const bool on = envFlag("PHOENIX_DELOCK_V2");
    return on;
}
inline bool lockProbe() {
    static const bool on = envFlag("AI_LOCK_PROBE");
    return on;
}
}  // namespace ws_flags
using ws_flags::delockV2;
using ws_flags::lockProbe;

/* Sanitize a workspace scope.  A scope may contain '/' (e.g.
   "mission-1/children/child-0-0"): every segment is sanitized separately so
   the parent (mission scope) and each helper box (children/<id> scope) get
   their own sandboxed subtree. */
inline std::string sanitizeScope(const std::string &scope) {
    std::string out;
    std::string seg;
    for (const char c : scope) {
        if (c == '/') {
            if (seg.empty()) seg = "x";
            if (!out.empty()) out.push_back('/');
            out += seg;
            seg.clear();
            continue;
        }
        const bool ok = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                        (c >= '0' && c <= '9') || c == '-' || c == '_';
        seg.push_back(ok ? c : '_');
    }
    if (!seg.empty()) {
        if (!out.empty()) out.push_back('/');
        out += seg;
    }
    return out.empty() ? std::string("shared") : out;
}

/**
 * Execute one sandboxed workspace operation.
 *
 * payload: {"action": "list"|"read"|"write"|"append"|"replace"|"delete"|"run",
 *           "path": "relative/path.md" (no "..", no absolute),
 *           "content": "..." (write/append/replace),
 *           "find": "..." (replace only)}
 *
 * Returns {ok: bool, result/error, bytes} - never throws.
 */
inline nlohmann::json workspaceExecute(const std::string &workspaceRoot,
                                       const std::string &missionId,
                                       const nlohmann::json &payload) {
    /* Align with MissionLifecycle in-memory deliverable cap (4 MiB).  The old
       256 KiB cap silently blocked append once tutorials grew, so the UI
       memory view and deliverable.md diverged / looked "truncated". */
    constexpr size_t kMaxFileBytes = 4u * 1024u * 1024u;
    const std::string action = payload.value("action", std::string());
    std::string rel = payload.value("path", std::string());

    if (action.empty()) {
        return nlohmann::json{{"ok", false}, {"error", "action required"}};
    }
    const fs::path root = fs::absolute(fs::path(workspaceRoot)) / sanitizeScope(missionId);

    auto resolve = [&](const std::string &p) -> std::pair<bool, fs::path> {
        if (p.empty() || p[0] == '/' || p[0] == '\\') return {false, {}};
        const fs::path relPath(p);
        if (relPath.is_absolute()) return {false, {}};
        for (const auto &part : relPath) {
            if (part == "..") return {false, {}};
        }
        fs::path target = root / relPath;
        std::error_code ec;
        const fs::path canon = fs::weakly_canonical(target, ec);
        if (ec) return {false, {}};
        const fs::path canonRoot = fs::weakly_canonical(root, ec);
        if (ec) return {false, {}};
        std::string rootStr = canonRoot.string();
        std::string targetStr = canon.string();
        if (targetStr.size() < rootStr.size() ||
            targetStr.compare(0, rootStr.size(), rootStr) != 0) return {false, {}};
        return {true, target};
    };

    auto readFile = [&](const fs::path &p) -> nlohmann::json {
        std::ifstream in(p, std::ios::binary);
        if (!in) return nlohmann::json{{"ok", false}, {"error", "cannot read: " + p.string()}};
        std::ostringstream ss;
        ss << in.rdbuf();
        std::string body = ss.str();
        bool truncated = false;
        if (body.size() > kMaxFileBytes) {
            /* Keep the sliding tail so the deliberator still sees recent work
               instead of hard-failing the whole tick. */
            body = body.substr(body.size() - kMaxFileBytes);
            truncated = true;
        }
        nlohmann::json out = {{"ok", true}, {"bytes", body.size()}, {"content", body}};
        if (truncated) out["truncated"] = true;
        return out;
    };

    if (action == "list") {
        std::error_code ec;
        fs::create_directories(root, ec);
        nlohmann::json files = nlohmann::json::array();
        if (fs::exists(root, ec)) {
            for (const auto &entry : fs::directory_iterator(root, ec)) {
                if (entry.is_regular_file()) {
                    files.push_back(nlohmann::json{{"name", entry.path().filename().string()},
                                                   {"bytes", static_cast<uint64_t>(entry.file_size(ec))}});
                }
            }
        }
        return nlohmann::json{{"ok", true}, {"files", files}};
    }

    if (action == "read") {
        const auto [ok, target] = resolve(rel);
        if (!ok) return nlohmann::json{{"ok", false}, {"error", "invalid path (sandboxed)"}};
        return readFile(target);
    }

    if (action == "write" || action == "append") {
        /* Models often emit {"action":"append","text":"..."} with no path. */
        if (rel.empty()) rel = "deliverable.md";
        std::string content = payload.value("content", std::string());
        if (content.empty() && payload.contains("text") &&
            payload["text"].is_string())
          content = payload["text"].get<std::string>();
        if (content.size() > kMaxFileBytes) {
            return nlohmann::json{{"ok", false}, {"error", "content exceeds size cap"}};
        }
        const auto [ok, target] = resolve(rel);
        if (!ok) return nlohmann::json{{"ok", false}, {"error", "invalid path (sandboxed)"}};
        std::error_code ec;
        fs::create_directories(target.parent_path(), ec);
        if (action == "append") {
            /* v10.4 de-locking / IO fast path: append the delta only.
               The legacy path reads the whole deliverable (up to 4 MiB) and
               rewrites it with truncation on every tick; joinDeliverableText
               only inspects the file TAIL, so under PHOENIX_DELOCK_V2 we read a
               4 KiB tail, compute the identical suffix and open with ios::app.
               Rare ambiguous cases (the ones-junk guard, trim-at-cap, unreadable
               file) fall back to the legacy full-file path - semantics are
               unchanged, only the IO shape differs. */
            if (delockV2()) {
                std::error_code fec;
                const bool exists = fs::exists(target, fec);
                std::uint64_t prevSize = 0;
                if (exists) {
                    const auto sz = fs::file_size(target, fec);
                    if (fec)
                        return nlohmann::json{{"ok", false},
                                              {"error", "cannot stat: " + target.string()}};
                    prevSize = static_cast<std::uint64_t>(sz);
                }
                constexpr std::uint64_t kTail = 4096;
                std::string tail;
                if (prevSize > 0) {
                    std::ifstream in(target, std::ios::binary);
                    if (!in)
                        return nlohmann::json{{"ok", false},
                                              {"error", "cannot read: " + target.string()}};
                    in.seekg(static_cast<std::streamoff>(
                        prevSize > kTail ? prevSize - kTail : 0));
                    std::ostringstream ts;
                    ts << in.rdbuf();
                    tail = ts.str();
                }
                std::string add = content;
                if (isDeliverablePath(rel)) {
                    add = sanitizeDeliverableActionContent(add);
                    if (add.empty())
                        return nlohmann::json{{"ok", false},
                                              {"error", "deliverable chunk dropped "
                                                        "(empty or language drift)"}};
                }
                const std::string chunk = trimCopy(add);
                if (chunk.empty())
                    return nlohmann::json{{"ok", true}, {"bytes", prevSize}};
                std::string suffix;
                bool fallback = false;
                if (prevSize == 0) {
                    suffix = chunk;
                } else {
                    const unsigned char last =
                        static_cast<unsigned char>(tail.back());
                    const unsigned char first =
                        static_cast<unsigned char>(chunk.front());
                    if (last == '.' && tail.size() >= 2 &&
                        std::isdigit(static_cast<unsigned char>(tail[tail.size() - 2])) &&
                        std::isdigit(first)) {
                        /* "2." + "5 billion" vs fence-spin: the guard needs the
                           whole body, so take the legacy path (rare). */
                        fallback = true;
                    } else {
                        const bool sep = !std::isspace(last) && !std::isspace(first);
                        suffix = std::string(sep ? "\n\n" : "") + chunk;
                    }
                }
                if (!fallback && prevSize + suffix.size() <= kMaxFileBytes) {
                    std::ofstream out(target, std::ios::binary | std::ios::app);
                    if (!out)
                        return nlohmann::json{{"ok", false},
                                              {"error", "cannot write: " + target.string()}};
                    out << suffix;
                    return nlohmann::json{{"ok", true},
                                          {"bytes", prevSize + suffix.size()},
                                          {"appendFast", true}};
                }
                /* rare: fall through to the legacy full-file path below */
            }
            const nlohmann::json existing = readFile(target);
            if (!existing.value("ok", false) && fs::exists(target, ec)) {
                return existing;
            }
            std::string prev = existing.value("ok", false)
                                   ? existing.value("content", std::string())
                                   : std::string();
            std::string add = content;
            if (isDeliverablePath(rel)) {
              add = sanitizeDeliverableActionContent(add);
              if (add.empty())
                return nlohmann::json{{"ok", false},
                                      {"error", "deliverable chunk dropped "
                                                "(empty or language drift)"}};
            }
            std::string merged = joinDeliverableText(prev, add);
            bool trimmed = false;
            if (merged.size() > kMaxFileBytes) {
                /* Prefer keeping the newest text (same policy as in-memory
                   Mission::deliverable). */
                merged = merged.substr(merged.size() - kMaxFileBytes);
                trimmed = true;
            }
            std::ofstream out(target, std::ios::binary | std::ios::trunc);
            if (!out) return nlohmann::json{{"ok", false}, {"error", "cannot write: " + target.string()}};
            out << merged;
            nlohmann::json res = {{"ok", true}, {"bytes", merged.size()}};
            if (trimmed) res["trimmedToCap"] = true;
            return res;
        }
        /* allowShrink: a code mission replaces the function. Document
           missions still refuse a shorter write so a fragment cannot
           wipe the draft. */
        if (isDeliverablePath(rel) && !payload.value("allowShrink", false)) {
          const nlohmann::json existing = readFile(target);
          const std::string prev = existing.value("ok", false)
                                       ? existing.value("content", std::string())
                                       : std::string();
          if (!prev.empty() && content.size() < prev.size()) {
            if (content.empty()) {
              return nlohmann::json{
                  {"ok", false},
                  {"error", "refuse empty overwrite of deliverable.md"},
                  {"bytes", prev.size()}};
            }
            const std::string kept =
                recoverDeliverableFromShorterWrite(prev, content);
            nlohmann::json res = {{"ok", true},
                                  {"bytes", kept.size()},
                                  {"refusedShrink", true}};
            if (kept == prev) {
              return res;
            }
            content = kept;
            std::ofstream recovered(target, std::ios::binary | std::ios::trunc);
            if (!recovered)
              return nlohmann::json{{"ok", false},
                                    {"error", "cannot write: " + target.string()}};
            recovered << content;
            res["bytes"] = content.size();
            return res;
          }
        }
        std::ofstream out(target, std::ios::binary | std::ios::trunc);
        if (!out) return nlohmann::json{{"ok", false}, {"error", "cannot write: " + target.string()}};
        out << content;
        return nlohmann::json{{"ok", true}, {"bytes", content.size()}};
    }

    if (action == "replace") {
        if (rel.empty()) rel = "deliverable.md";
        std::string find = payload.value("find", std::string());
        if (find.empty() && payload.contains("old") && payload["old"].is_string())
          find = payload["old"].get<std::string>();
        std::string content = payload.value("content", std::string());
        if (content.empty() && payload.contains("new") && payload["new"].is_string())
          content = payload["new"].get<std::string>();
        if (find.empty())
          return nlohmann::json{{"ok", false}, {"error", "replace requires find"}};
        const auto [ok, target] = resolve(rel);
        if (!ok) return nlohmann::json{{"ok", false}, {"error", "invalid path (sandboxed)"}};
        const nlohmann::json existing = readFile(target);
        if (!existing.value("ok", false))
          return existing;
        std::string prev = existing.value("content", std::string());
        const auto pos = prev.find(find);
        if (pos == std::string::npos)
          return nlohmann::json{{"ok", false}, {"error", "find text not in file"}};
        if (isDeliverablePath(rel)) {
          content = sanitizeDeliverableActionContent(content);
          if (content.empty() && !payload.value("content", std::string()).empty())
            return nlohmann::json{{"ok", false},
                                  {"error", "deliverable replace dropped "
                                            "(empty or language drift)"}};
        }
        std::string merged = prev.substr(0, pos) + content +
                             prev.substr(pos + find.size());
        if (merged.size() > kMaxFileBytes)
          merged = merged.substr(merged.size() - kMaxFileBytes);
        std::ofstream out(target, std::ios::binary | std::ios::trunc);
        if (!out) return nlohmann::json{{"ok", false}, {"error", "cannot write: " + target.string()}};
        out << merged;
        return nlohmann::json{{"ok", true}, {"bytes", merged.size()}};
    }

    if (action == "run") {
        /* Sandboxed script plugin: only a .py file inside this workspace,
           executed with python3 via -c chdir+runpy (no shell). */
        if (rel.empty())
          return nlohmann::json{{"ok", false}, {"error", "run requires path"}};
        if (rel.size() < 3 || rel.substr(rel.size() - 3) != ".py")
          return nlohmann::json{{"ok", false}, {"error", "run allows .py only"}};
        const auto [ok, target] = resolve(rel);
        if (!ok) return nlohmann::json{{"ok", false}, {"error", "invalid path (sandboxed)"}};
        std::error_code ec;
        if (!fs::exists(target, ec))
          return nlohmann::json{{"ok", false}, {"error", "script not found"}};
        const std::string script = target.string();
        const std::string cwd = root.string();
        if (script.find("'''") != std::string::npos ||
            cwd.find("'''") != std::string::npos)
          return nlohmann::json{{"ok", false}, {"error", "path not runnable"}};
        const int timeoutMs = payload.value("timeoutMs", 30000);
        std::string py =
            "import os,runpy; os.chdir(r'''" + cwd +
            "'''); runpy.run_path(r'''" + script + "''')";
        phoenix::subprocess::RunRequest req;
        req.command = "python3";
        req.args = {"-c", py};
        req.timeoutMs = std::max(1000, std::min(timeoutMs, 120000));
        req.maxOutputBytes = 64u * 1024u;
        auto ran = phoenix::subprocess::run(req);
        if (!ran.started)
          return nlohmann::json{{"ok", false},
                                {"error", ran.error.empty()
                                              ? "python3 not started"
                                              : ran.error}};
        nlohmann::json out = {{"ok", ran.exitCode == 0 && !ran.timedOut},
                              {"exitCode", ran.exitCode},
                              {"stdout", ran.stdoutText},
                              {"stderr", ran.stderrText}};
        if (ran.timedOut) out["error"] = ran.error;
        else if (ran.exitCode != 0 && out["ok"] == false)
          out["error"] = ran.stderrText.empty() ? ran.error : ran.stderrText;
        return out;
    }

    if (action == "delete") {
        const auto [ok, target] = resolve(rel);
        if (!ok) return nlohmann::json{{"ok", false}, {"error", "invalid path (sandboxed)"}};
        std::error_code ec;
        if (!fs::remove(target, ec)) {
            return nlohmann::json{{"ok", false}, {"error", "cannot delete: " + target.string()}};
        }
        return nlohmann::json{{"ok", true}, {"bytes", 0}};
    }

    return nlohmann::json{{"ok", false}, {"error", "unknown action: " + action}};
}


/* ======================= v8.x L1 lookup cache =======================
 * Response memoization + repetition guard for the mission deliberator.
 * On RDK CPU one tick costs minutes; when the dynamic part of the prompt
 * is (near-)identical to the previous tick the model would repeat itself,
 * so we skip the LLM entirely and replay nothing (the workspace text is
 * already there).  Similarity is a lightweight 4-gram Jaccard over the
 * dynamic prompt key - no external embedding dependency, safe to compile
 * standalone (gtests include this header without main.cpp parts). */

namespace ws_cache_detail {
inline uint64_t wsHash4(const std::string &s, size_t start, size_t end) {
    uint64_t h = 1469598103934665603ULL;
    for (size_t i = start; i < end; ++i) {
        h ^= static_cast<unsigned char>(s[i]);
        h *= 1099511628211ULL;
    }
    return h;
}
}  // namespace ws_cache_detail

inline double workspaceJaccard(const std::string &a, const std::string &b) {
    if (a == b) return 1.0;
    if (a.size() < 4 || b.size() < 4) return a == b ? 1.0 : 0.0;
    std::vector<uint64_t> ga, gb;
    ga.reserve(a.size());
    gb.reserve(b.size());
    for (size_t i = 0; i + 4 <= a.size(); ++i)
        ga.push_back(ws_cache_detail::wsHash4(a, i, i + 4));
    for (size_t i = 0; i + 4 <= b.size(); ++i)
        gb.push_back(ws_cache_detail::wsHash4(b, i, i + 4));
    std::sort(ga.begin(), ga.end());
    std::sort(gb.begin(), gb.end());
    size_t inter = 0, i = 0, j = 0;
    while (i < ga.size() && j < gb.size()) {
        if (ga[i] == gb[j]) { ++inter; ++i; ++j; }
        else if (ga[i] < gb[j]) ++i;
        else ++j;
    }
    const size_t un = ga.size() + gb.size() - inter;
    return un == 0 ? 1.0 : static_cast<double>(inter) / static_cast<double>(un);
}

/* Shared cache state: C++17 inline variables so EVERY translation unit
 * (main.cpp + gtests) shares ONE table - a function-local static here
 * would split Get and Put into two unrelated tables and silently disable
 * the whole L1 cache. */
namespace ws_cache_detail {
struct WsCacheEntry {
    std::string key;
    std::string reply;
};
inline std::mutex gWsCacheMu;
inline std::unordered_map<std::string, std::vector<WsCacheEntry>> gWsCacheTable;

/* ===================== v10.4 de-locking: L1 cache path B =================
 * PHOENIX_DELOCK_V2=1 switches the L1 cache to:
 *   - 16 per-scope shards (missions hash to different locks),
 *   - std::shared_mutex: concurrent GETs (one per running mission tick) never
 *     serialise on each other, PUTs take the write lock,
 *   - SNAPSHOT-UNDER-LOCK / JACCARD-OUTSIDE: the shard lock is held only long
 *     enough to copy the candidate key handles (shared_ptr), the O(n^2)
 *     4-gram Jaccard comparison then runs after the lock is released.
 * The legacy global-mutex table stays intact (used when the flag is off) so
 * the isolated before/after burst can compare both paths in ONE binary.
 *
 * AI_LOCK_PROBE=1 makes both paths emit wait/hold statistics to stderr every
 * 256 cache operations - the isolated burst harness consumes these lines to
 * report measured hold times instead of guesses.
 * ======================================================================== */


struct WsProbe {
    std::atomic<uint64_t> ops{0};
    std::atomic<uint64_t> waitNs{0};
    std::atomic<uint64_t> holdNs{0};
    std::atomic<uint64_t> maxHoldNs{0};
    const char *label = "";
    void record(uint64_t wait, uint64_t hold) {
        if (!lockProbe()) return;
        waitNs.fetch_add(wait, std::memory_order_relaxed);
        holdNs.fetch_add(hold, std::memory_order_relaxed);
        uint64_t cur = maxHoldNs.load(std::memory_order_relaxed);
        while (hold > cur &&
               !maxHoldNs.compare_exchange_weak(cur, hold, std::memory_order_relaxed)) {
        }
        const uint64_t n = ops.fetch_add(1, std::memory_order_relaxed) + 1;
        if (n % 256 == 0) {
            std::fprintf(stderr,
                         "[delock-probe] %s ops=%llu avg_wait_us=%.1f "
                         "avg_hold_us=%.1f max_hold_us=%.1f\n",
                         label, (unsigned long long)n,
                         (double)waitNs.load(std::memory_order_relaxed) / n / 1000.0,
                         (double)holdNs.load(std::memory_order_relaxed) / n / 1000.0,
                         (double)maxHoldNs.load(std::memory_order_relaxed) / 1000.0);
            std::fflush(stderr);
        }
    }
};
inline WsProbe gWsV2Probe{};
inline WsProbe gWsLegacyProbe{};

struct WsCacheShard {
    mutable std::shared_mutex mu;
    /* Shared key handles only: workspaceCacheGet returns a bool, it never needs
       the cached reply, so the read path copies pointers (cheap) and does the
       Jaccard scoring outside the lock. */
    std::unordered_map<std::string, std::vector<std::shared_ptr<const std::string>>> table;
};
inline constexpr size_t kWsShards = 16;
inline WsCacheShard gWsCacheShardsV2[kWsShards];
inline size_t wsShardFor(const std::string &scope) {
    return std::hash<std::string>{}(scope) & (kWsShards - 1);
}
inline double nsBetween(const std::chrono::steady_clock::time_point &a,
                        const std::chrono::steady_clock::time_point &b) {
    return static_cast<double>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(b - a).count());
}
}  // namespace ws_cache_detail

/* Get a cached response for (scope, key).  Returns false when nothing is
 * similar enough (>= simThreshold, default 0.95). */
inline bool workspaceCacheGet(const std::string &scope, const std::string &key,
                              double simThreshold) {
    using namespace ws_cache_detail;
    if (delockV2()) {
        auto t0 = std::chrono::steady_clock::now();
        auto &sh = gWsCacheShardsV2[wsShardFor(scope)];
        std::vector<std::shared_ptr<const std::string>> snap;
        {
            std::shared_lock<std::shared_mutex> lock(sh.mu);
            const auto it = sh.table.find(scope);
            if (it != sh.table.end()) snap = it->second;
        }
        const auto t1 = std::chrono::steady_clock::now();
        bool hit = false;
        for (const auto &candidate : snap) {
            if (candidate && workspaceJaccard(*candidate, key) >= simThreshold) {
                hit = true;
                break;
            }
        }
        const auto t2 = std::chrono::steady_clock::now();
        gWsV2Probe.label = "ws_cache_v2_get";
        gWsV2Probe.record(static_cast<uint64_t>(nsBetween(t0, t1)),
                          static_cast<uint64_t>(nsBetween(t1, t2)));
        return hit;
    }
    auto t0 = std::chrono::steady_clock::now();
    bool hit = false;
    auto t1 = t0;
    auto t2 = t0;
    {
        std::lock_guard<std::mutex> lock(gWsCacheMu);
        t1 = std::chrono::steady_clock::now();
        const auto it = gWsCacheTable.find(scope);
        if (it != gWsCacheTable.end()) {
            for (const auto &e : it->second) {
                if (workspaceJaccard(e.key, key) >= simThreshold) {
                    hit = true;
                    break;
                }
            }
        }
        t2 = std::chrono::steady_clock::now();
    }
    gWsLegacyProbe.label = "ws_cache_legacy_get";
    gWsLegacyProbe.record(static_cast<uint64_t>(nsBetween(t0, t1)),
                          static_cast<uint64_t>(nsBetween(t1, t2)));
    return hit;
}

/* Store/refresh the newest (key, reply) for a scope; LRU cap 64 entries. */
inline void workspaceCachePut(const std::string &scope, const std::string &key,
                              const std::string &reply) {
    (void)reply; /* path B only needs the key for similarity lookups */
    using namespace ws_cache_detail;
    if (delockV2()) {
        auto t0 = std::chrono::steady_clock::now();
        auto &sh = gWsCacheShardsV2[wsShardFor(scope)];
        {
            std::unique_lock<std::shared_mutex> lock(sh.mu);
            auto &v = sh.table[scope];
            v.emplace_back(std::make_shared<const std::string>(key));
            if (v.size() > 64) v.erase(v.begin());
        }
        const auto t1 = std::chrono::steady_clock::now();
        gWsV2Probe.label = "ws_cache_v2_put";
        gWsV2Probe.record(static_cast<uint64_t>(nsBetween(t0, t1)), 0);
        return;
    }
    auto t0 = std::chrono::steady_clock::now();
    auto t1 = t0;
    auto t2 = t0;
    {
        std::lock_guard<std::mutex> lock(gWsCacheMu);
        t1 = std::chrono::steady_clock::now();
        auto &v = gWsCacheTable[scope];
        v.push_back({key, reply});
        if (v.size() > 64) v.erase(v.begin());
        t2 = std::chrono::steady_clock::now();
    }
    gWsLegacyProbe.label = "ws_cache_legacy_put";
    gWsLegacyProbe.record(static_cast<uint64_t>(nsBetween(t0, t1)),
                          static_cast<uint64_t>(nsBetween(t1, t2)));
}

/** Drop L1 cache entries for one mission scope (parent or child path). */
inline void workspaceCacheClearScope(const std::string &scope) {
    using namespace ws_cache_detail;
    if (delockV2()) {
        /* Scope lookup is sharded; prefix removals must sweep every shard
           (rare admin/lifecycle-reset path, not a hot path). */
        for (size_t s = 0; s < kWsShards; ++s) {
            std::unique_lock<std::shared_mutex> lock(gWsCacheShardsV2[s].mu);
            auto &table = gWsCacheShardsV2[s].table;
            table.erase(scope);
            const std::string prefix = scope + "/";
            for (auto it = table.begin(); it != table.end();) {
                if (it->first.rfind(prefix, 0) == 0)
                    it = table.erase(it);
                else
                    ++it;
            }
        }
        return;
    }
    std::lock_guard<std::mutex> lock(gWsCacheMu);
    gWsCacheTable.erase(scope);
    const std::string prefix = scope + "/";
    for (auto it = gWsCacheTable.begin(); it != gWsCacheTable.end();) {
        if (it->first.rfind(prefix, 0) == 0)
            it = gWsCacheTable.erase(it);
        else
            ++it;
    }
}

/** Wipe the on-disk sandbox for a scope so a new lifecycle starts clean. */
inline bool workspaceResetScope(const std::string &workspaceRoot,
                                const std::string &scope) {
    const fs::path root =
        fs::absolute(fs::path(workspaceRoot)) / sanitizeScope(scope);
    std::error_code ec;
    fs::remove_all(root, ec);
    fs::create_directories(root, ec);
    return !ec;
}

}  // namespace mission
}  // namespace phoenix
