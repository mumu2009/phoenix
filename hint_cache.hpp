/* hint_cache.hpp - bounded TTL cache for the frontend one-sentence hint.

   Problem (doc/v10.1/gpu_efficiency_and_rsi_trial.md Table 10 #5): the
   frontend summary ("describe this conversation in one sentence",
   /v1/chat/completions, max_tokens=32) was regenerated on every poll - 320
   calls in 17 min (~3.2 s cadence), ~92 % of all GPU requests and ~90 % of
   GPU busy time - although the conversation had not changed between polls.
   The hint keywords change every poll because they are derived from the
   recurrent hidden state, so exact prompt dedupe cannot hit.  The cache key
   is therefore the CONVERSATION WINDOW, not the generated keywords:

       key = sessionId + hash(conversation / context window)

   Contract:
     * hit  - the exact string stored for that conversation is returned
              byte-for-byte (no model call, no prompt tokens burned);
     * miss - caller regenerates and stores;
     * TTL  - configured in ms by frontend.hintCacheMs (0 disables);
     * bound- at most frontend.hintCacheMaxEntries entries; oldest evicted;
     * invalidate on a new user turn or an explicit refresh.
   Pure C++17, no I/O; unit-testable without the HTTP server (see
   tmp/v10.1_fixes/hint_cache_harness.cpp). */
#pragma once

#include <algorithm>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <list>
#include <mutex>
#include <string>
#include <unordered_map>

namespace phoenix
{
namespace hint
{

/* FNV-1a 64 bit.  Stable across runs/platforms (unlike std::hash), so the
   same conversation hashes identically in every process. */
inline uint64_t fnv1a64(const std::string &s, uint64_t seed = 1469598103934665603ULL)
{
    uint64_t h = seed;
    for (unsigned char c : s)
    {
        h ^= static_cast<uint64_t>(c);
        h *= 1099511628211ULL;
    }
    return h;
}

/* The conversation/context-window hash.  Includes the window text verbatim;
   callers prepend the session id so two sessions with identical text never
   share an entry.

   Domain separation (v10.1 audit fix): a raw FNV chain over session+window is
   ambiguous at the boundary - fnv("aa", "") == fnv("a", "a") because hashing
   "a" twice from the basis is the same byte stream.  A 0x1f separator between
   the fields removes the ambiguity without changing the cache contract. */
inline uint64_t hashConversation(const std::string &sessionId,
                                 const std::string &conversationWindow,
                                 const std::string &mode = {})
{
    const uint64_t s = fnv1a64(sessionId);
    const uint64_t c = fnv1a64(std::string("\x1f") + conversationWindow, s);
    return mode.empty() ? c : fnv1a64(std::string("\x1f") + mode, c);
}

inline int64_t nowMs()
{
    return static_cast<int64_t>(
        std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now().time_since_epoch())
            .count());
}

struct HintStats
{
    long hits{0};
    long misses{0};
    long stores{0};
    long invalidations{0};
    long evictions{0};
    long expired{0};
    long long savedCalls{0};      /* one per hit that avoided a model call */
    long long savedTokens{0};     /* estimated prompt+generation tokens avoided */
};

struct HintLookup
{
    bool hit{false};
    std::string hint;
    int64_t ageMs{0};
    int64_t savedTokens{0};
    /* miss diagnostics: "fresh" | "expired" | "disabled" | "refresh" */
    std::string reason;
};

/* Bounded TTL cache.  Thread-safe: the HTTP frontend polls /context/hint from
   several drogon IO threads. */
class HintCache
{
public:
    explicit HintCache(int64_t ttlMs = 30000, size_t maxEntries = 256)
        : ttlMs_(ttlMs), maxEntries_(maxEntries == 0 ? 1 : maxEntries) {}

    void setTtlMs(int64_t ttlMs)
    {
        std::lock_guard<std::mutex> lk(mu_);
        ttlMs_ = ttlMs;
    }
    int64_t ttlMs() const
    {
        std::lock_guard<std::mutex> lk(mu_);
        return ttlMs_;
    }
    void setMaxEntries(size_t maxEntries)
    {
        std::lock_guard<std::mutex> lk(mu_);
        maxEntries_ = maxEntries == 0 ? 1 : maxEntries;
        evictLocked();
    }
    size_t maxEntries() const
    {
        std::lock_guard<std::mutex> lk(mu_);
        return maxEntries_;
    }

    /* Look up one conversation.  A ttl <= 0 means the cache is disabled and
       every lookup is a miss with reason "disabled". */
    HintLookup lookup(const std::string &sessionId, uint64_t convHash,
                      int64_t now = nowMs())
    {
        HintLookup out;
        std::lock_guard<std::mutex> lk(mu_);
        if (ttlMs_ <= 0)
        {
            out.reason = "disabled";
            ++stats_.misses;
            return out;
        }
        const std::string key = makeKey(sessionId, convHash);
        auto it = index_.find(key);
        if (it == index_.end())
        {
            out.reason = "fresh";
            ++stats_.misses;
            return out;
        }
        const int64_t age = now - it->second->storedAtMs;
        if (age < 0 || age >= ttlMs_)
        {
            eraseLocked(it);
            out.reason = "expired";
            ++stats_.expired;
            ++stats_.misses;
            return out;
        }
        /* LRU touch: move to front. */
        lru_.splice(lru_.begin(), lru_, it->second);
        out.hit = true;
        out.hint = it->second->hint;
        out.ageMs = age;
        out.savedTokens = it->second->savedTokens;
        ++stats_.hits;
        ++stats_.savedCalls;
        stats_.savedTokens += it->second->savedTokens;
        return out;
    }

    /* Store the freshly generated hint.  An empty hint (model fallback) is
       not cached: caching an empty string would hide later recovery. */
    void store(const std::string &sessionId, uint64_t convHash,
               const std::string &hint, int64_t now = nowMs(),
               int64_t savedTokens = 0)
    {
        if (hint.empty())
            return;
        std::lock_guard<std::mutex> lk(mu_);
        if (ttlMs_ <= 0)
            return;
        const std::string key = makeKey(sessionId, convHash);
        auto it = index_.find(key);
        if (it != index_.end())
        {
            it->second->hint = hint;
            it->second->storedAtMs = now;
            it->second->savedTokens = savedTokens;
            lru_.splice(lru_.begin(), lru_, it->second);
        }
        else
        {
            lru_.push_front(Node{sessionId, convHash, hint, now, savedTokens});
            index_[key] = lru_.begin();
        }
        ++stats_.stores;
        evictLocked();
    }

    /* New user turn / assistant reply: drop every entry of that session. */
    bool invalidateSession(const std::string &sessionId)
    {
        std::lock_guard<std::mutex> lk(mu_);
        bool any = false;
        /* The index key is sessionId + '#' + hex hash; iterate only that
           session's bucket.  maxEntries is small (<= 1024), so a full scan
           is cheaper than a second index. */
        for (auto it = index_.begin(); it != index_.end();)
        {
            if (it->second->sessionId == sessionId)
            {
                lru_.erase(it->second);
                it = index_.erase(it);
                any = true;
            }
            else
            {
                ++it;
            }
        }
        if (any)
            ++stats_.invalidations;
        return any;
    }

    void clear()
    {
        std::lock_guard<std::mutex> lk(mu_);
        index_.clear();
        lru_.clear();
    }

    HintStats stats() const
    {
        std::lock_guard<std::mutex> lk(mu_);
        return stats_;
    }

    size_t size() const
    {
        std::lock_guard<std::mutex> lk(mu_);
        return lru_.size();
    }

private:
    struct Node
    {
        std::string sessionId;
        uint64_t convHash{0};
        std::string hint;
        int64_t storedAtMs{0};
        int64_t savedTokens{0};
    };

    static std::string makeKey(const std::string &sessionId, uint64_t convHash)
    {
        static const char *hex = "0123456789abcdef";
        char buf[17];
        for (int i = 15; i >= 0; --i)
        {
            buf[i] = hex[convHash & 0xF];
            convHash >>= 4;
        }
        buf[16] = '\0';
        return sessionId + "#" + std::string(buf);
    }

    void eraseLocked(std::unordered_map<std::string,
                                       std::list<Node>::iterator>::iterator it)
    {
        lru_.erase(it->second);
        index_.erase(it);
    }

    void evictLocked()
    {
        while (lru_.size() > maxEntries_)
        {
            const Node &victim = lru_.back();
            const std::string key = makeKey(victim.sessionId, victim.convHash);
            index_.erase(key);
            lru_.pop_back();
            ++stats_.evictions;
        }
    }

    mutable std::mutex mu_;
    int64_t ttlMs_{30000};
    size_t maxEntries_{256};
    std::list<Node> lru_; /* front = most recently used */
    std::unordered_map<std::string, std::list<Node>::iterator> index_;
    HintStats stats_;
};

} // namespace hint
} // namespace phoenix
