/* hint_cache_harness.cpp - isolated verification of v10.1 fix 1.
 *
 * Uses the SAME hint_cache.hpp the frontend server compiles.  The "model" is a
 * deterministic temp-0 stand-in for the /v1/chat/completions summary call: the
 * same conversation window always yields the same sentence bytes, so serving
 * the cached copy is provably equivalent to regenerating it.
 *
 * Scenarios:
 *   A. same conversation repeated  -> 1 model call + N cache hits
 *   B. 5-min identical poll load   -> model-call count with/without the cache
 *   C. new user turn / explicit refresh invalidates (never serves stale)
 *   D. TTL boundary (ttl-1 hit, ttl miss)
 *   E. bounded: > maxEntries distinct sessions evicts, never grows unbounded
 *   F. hintCacheMs=0 disables the cache (pre-fix behaviour)
 *   G. byte-for-byte equality: cached hit == fresh temp-0 generation
 *
 * Build (sidecar only; never touches production):
 *   g++ -std=c++20 -O2 -I<repo> hint_cache_harness.cpp -o hint_cache_harness.exe
 */
#include "hint_cache.hpp"

#include <cstdio>
#include <iostream>
#include <string>

using phoenix::hint::HintCache;
using phoenix::hint::hashConversation;

namespace
{

int g_fail = 0;
void check(bool ok, const std::string &what)
{
    std::cout << (ok ? "[PASS] " : "[FAIL] ") << what << std::endl;
    if (!ok) ++g_fail;
}

/* Deterministic temp-0 "summary model": same conversation => same bytes. */
std::string simulateModel(const std::string &sessionId,
                          const std::string &conversation, long &calls,
                          long long &tokens)
{
    ++calls;
    const uint64_t h = hashConversation(sessionId, conversation);
    char buf[96];
    std::snprintf(buf, sizeof(buf),
                  "The conversation was about topic %016llx.",
                  static_cast<unsigned long long>(h));
    /* prompt (~ conversation/4 + 40) + generation (32, the configured
       summary_model.maxTokens). */
    tokens += static_cast<long long>(conversation.size() / 4) + 40 + 32;
    return std::string(buf);
}

struct PollResult
{
    bool cached{false};
    std::string hint;
    long calls{0};
    long hits{0};
    long long tokens{0};
    int64_t savedTokens{0};
};

PollResult poll(HintCache &cache, const std::string &sid, const std::string &conv,
                long &calls, long long &tokens, int64_t nowMs,
                bool refresh = false)
{
    PollResult out;
    const uint64_t h = hashConversation(sid, conv);
    if (refresh)
    {
        cache.invalidateSession(sid);
    }
    else
    {
        const auto hit = cache.lookup(sid, h, nowMs);
        if (hit.hit)
        {
            out.cached = true;
            out.hint = hit.hint;
            out.savedTokens = hit.savedTokens;
            ++out.hits;
            return out;
        }
    }
    out.hint = simulateModel(sid, conv, calls, tokens);
    cache.store(sid, h, out.hint, nowMs,
                static_cast<int64_t>(conv.size() / 4) + 40 + 32);
    return out;
}

} // namespace

int main(int argc, char **argv)
{
    const int64_t kTtlMs =
        argc > 1 ? std::stoll(argv[1]) : 30000; // frontend.hintCacheMs

    /* ---- A. same conversation repeated -> 1 model call + N hits ---- */
    {
        long calls = 0;
        long long tokens = 0;
        HintCache cache(kTtlMs, 256);
        const std::string sid = "session-A";
        const std::string conv =
            "[Conversation history:\n  User: how do I tune the GPU guard?\n]";
        PollResult first;
        int64_t now = 1000000;
        for (int i = 0; i < 10; ++i)
        {
            const auto r = poll(cache, sid, conv, calls, tokens, now);
            if (i == 0) first = r;
            if (i == 0)
                std::cout << "[hint-cache] miss session=" << sid
                          << " reason=fresh (model call #" << calls << ")"
                          << std::endl;
            else
                std::cout << "[hint-cache] hit session=" << sid
                          << " age_ms=" << (i * 1000)
                          << " saved_calls=1 saved_tokens=" << r.savedTokens
                          << " hits_total=" << cache.stats().hits
                          << " saved_tokens_total="
                          << cache.stats().savedTokens << std::endl;
            now += 1000; // 1 s poll cadence
        }
        const auto st = cache.stats();
        std::cout << "[scenario-A] requests=10 model_calls=" << calls
                  << " cache_hits=" << st.hits
                  << " saved_tokens=" << st.savedTokens << std::endl;
        check(calls == 1, "A: 10 identical polls -> exactly 1 model call");
        check(st.hits == 9, "A: 10 identical polls -> 9 cache hits");
        check(st.savedCalls == 9, "A: savedCalls counts every avoided call");
        check(st.savedTokens >= 9 * 32, "A: savedTokens >= 32/output tokens per hit");
        check(!first.cached, "A: first request is a miss");
    }

    /* ---- B. 5-min identical load: model-call count drop ---- */
    {
        constexpr int64_t kIntervalMs = 3200; // audited ~3.2 s poll cadence
        constexpr int64_t kWindowMs = 300000;
        long callsOff = 0, callsOn = 0;
        long long tokensOff = 0, tokensOn = 0;
        long hitsOff = 0, hitsOn = 0;
        {
            HintCache off(0, 256); // disabled = pre-fix behaviour
            HintCache on(kTtlMs, 256);
            const std::string sid = "session-B";
            const std::string conv = "identical conversation window for 5 minutes";
            for (int64_t t = 0; t < kWindowMs; t += kIntervalMs)
            {
                const auto a = poll(off, sid, conv, callsOff, tokensOff, t);
                const auto b = poll(on, sid, conv, callsOn, tokensOn, t);
                hitsOff += a.hits;
                hitsOn += b.hits;
            }
        }
        const long requests = (kWindowMs + kIntervalMs - 1) / kIntervalMs;
        const double drop =
            callsOff > 0 ? 100.0 * (callsOff - callsOn) / callsOff : 0.0;
        std::cout << "[scenario-B] window_ms=" << kWindowMs
                  << " interval_ms=" << kIntervalMs << " requests=" << requests
                  << " model_calls_without_cache=" << callsOff
                  << " model_calls_with_cache=" << callsOn << " hits=" << hitsOn
                  << " gpu_request_drop_pct=" << drop << std::endl;
        check(callsOff == requests, "B: without cache every poll is a model call");
        check(callsOn == 10, "B: ttl=30s over 300s -> 10 calls (one per TTL)");
        check(hitsOn == requests - callsOn, "B: every other poll is a hit");
        check(drop > 85.0, "B: GPU request count drops >85% on identical load");
    }

    /* ---- C. new user turn / explicit refresh invalidates ---- */
    {
        long calls = 0;
        long long tokens = 0;
        HintCache cache(kTtlMs, 256);
        const std::string sid = "session-C";
        std::string conv = "first user turn";
        int64_t now = 5000000;
        for (int i = 0; i < 4; ++i) // 1 miss + 3 hits
        {
            poll(cache, sid, conv, calls, tokens, now);
            now += 1000;
        }
        check(calls == 1, "C: 4 polls before the turn -> 1 call");
        /* new user turn: the chat proxy invalidates explicitly */
        cache.invalidateSession(sid);
        const auto afterTurn =
            poll(cache, sid, conv + " + second user turn", calls, tokens, now);
        check(calls == 2, "C: new user turn forces a fresh model call");
        check(!afterTurn.cached, "C: new user turn is a miss");
        /* explicit refresh with an unchanged conversation */
        now += 1000;
        const auto refreshed =
            poll(cache, sid, conv + " + second user turn", calls, tokens, now,
                 /*refresh=*/true);
        check(!refreshed.cached && calls == 3,
              "C: explicit refresh regenerates even when unchanged");
        /* and the refreshed bytes still equal a fresh temp-0 generation */
        long c2 = 0;
        long long t2 = 0;
        const std::string fresh =
            simulateModel(sid, conv + " + second user turn", c2, t2);
        check(refreshed.hint == fresh,
              "C: refreshed hint byte-equals fresh temp-0 generation");
    }

    /* ---- D. TTL boundary ---- */
    {
        HintCache cache(1000, 8);
        const std::string sid = "session-D";
        const std::string conv = "ttl boundary";
        const uint64_t h = hashConversation(sid, conv);
        cache.store(sid, h, "sentence", 1000, 50);
        check(cache.lookup(sid, h, 1000 + 999).hit, "D: ttl-1 is still a hit");
        check(!cache.lookup(sid, h, 1000 + 1000).hit, "D: ttl is an expired miss");
        check(cache.stats().expired == 1, "D: expiry counted");
    }

    /* ---- E. bounded size ---- */
    {
        HintCache cache(kTtlMs, 256);
        for (int i = 0; i < 1000; ++i)
        {
            const std::string sid = "session-E-" + std::to_string(i);
            const std::string conv = "conversation " + std::to_string(i);
            cache.store(sid, hashConversation(sid, conv), "hint " + std::to_string(i),
                        1000 + i, 40);
        }
        const auto st = cache.stats();
        check(cache.size() <= 256, "E: cache stays bounded at maxEntries");
        check(st.evictions >= 744, "E: evictions counted");
    }

    /* ---- F. hintCacheMs=0 disables ---- */
    {
        long calls = 0;
        long long tokens = 0;
        HintCache cache(0, 256);
        for (int i = 0; i < 5; ++i)
            poll(cache, "session-F", "disabled", calls, tokens, 1000 + i);
        check(calls == 5, "F: ttl=0 -> every poll calls the model (pre-fix)");
        check(cache.stats().hits == 0, "F: ttl=0 -> zero hits");
    }

    /* ---- G. byte equality, cached vs fresh at temp 0 ---- */
    {
        long calls = 0;
        long long tokens = 0;
        HintCache cache(kTtlMs, 256);
        const std::string sid = "session-G";
        const std::string conv = "byte equality conversation";
        const auto miss = poll(cache, sid, conv, calls, tokens, 9000);
        const auto hit = poll(cache, sid, conv, calls, tokens, 9000 + 1000);
        long c2 = 0;
        long long t2 = 0;
        const std::string fresh = simulateModel(sid, conv, c2, t2);
        check(hit.cached, "G: second poll is a hit");
        check(miss.hint == hit.hint, "G: cached hint == initially generated bytes");
        check(hit.hint == fresh,
              "G: cached hint == fresh temp-0 generation (byte comparison)");
    }

    std::cout << (g_fail == 0 ? "RESULT: ALL PASS" : "RESULT: FAILURES")
              << " failures=" << g_fail << std::endl;
    return g_fail == 0 ? 0 : 1;
}
