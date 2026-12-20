/* phoenix_self_call.hpp - in-process Phoenix self-call module interface.
 *
 * A self-call is a nested invocation of Phoenix from inside a running Phoenix
 * process, routed through the module/addon pipeline:
 *
 *   gateway route / addon tool -> addons/phoenix_self_addon -> module_mount
 *   PhoenixSelfCall factory -> IPhoenixSelfCall::invoke -> registered nested
 *   handler (observe()+iterate() on a fresh, isolated memory scope).
 *
 * Security / isolation contract:
 *   - authorization is fail-closed: without an installed authorizer, or when
 *     the authorizer rejects the request's token, invoke() performs no work;
 *   - every call runs with a fresh isolated session/scope id derived from the
 *     caller session plus a process-wide sequence number, never the caller's
 *     own session;
 *   - nested self-calls are bounded by maxDepth (default 1) using a
 *     thread-local depth counter, so a handler cannot recurse without bound.
 *
 * Integration note (v3): the implementation is header-only inline so the
 * module needs NO edit to the shared compile.bat / compile_gtest.bat source
 * lists.  That keeps the self-call integration off the same COMMON_SOURCES
 * line the blocker-repair lane also edits.
 */
#pragma once

#include <algorithm>
#include <atomic>
#include <cctype>
#include <cstdint>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <utility>

#include <nlohmann/json.hpp>

namespace phoenix::selfcall {

using json = nlohmann::json;
using RegistrationToken = std::uint64_t;

struct SelfCallRequest {
    std::string text;                  /* task text for the nested invocation */
    std::string sessionId;             /* caller session (lineage only) */
    std::string purpose;               /* free-form label for logs/meta */
    std::string authToken;             /* credential checked by authorizer */
    int maxDepth{1};                   /* max nested self-call depth (1..4) */
    json options = json::object();     /* opaque caller options */
    /* Filled by the module for the nested handler: a fresh isolated scope. */
    std::string isolatedSessionId;
};

struct SelfCallResult {
    bool ok{false};
    bool handled{false};
    std::string reply;
    std::string error;
    json result = json::object();
    json meta = json::object();
};

/* Module interface registered in module_mount::ModuleRegistry. */
class IPhoenixSelfCall {
public:
    virtual ~IPhoenixSelfCall() = default;
    virtual SelfCallResult invoke(const SelfCallRequest &request) = 0;
    virtual bool authorized(const SelfCallRequest &request) const = 0;
};

/* The nested Phoenix operation. Receives the request (with isolatedSessionId
 * populated) and must return JSON: {"ok":bool,"reply":string,"result":...}. */
using Handler = std::function<json(const SelfCallRequest &, const json &options)>;
/* Credential check. No authorizer installed => every self-call is denied. */
using Authorizer = std::function<bool(const SelfCallRequest &)>;

/* Process-wide default module (also returned by the module_mount factory). */
std::shared_ptr<IPhoenixSelfCall> sharedPhoenixSelfCall();

/* Installed at startup by the gateway. clear* only clears if the token matches
 * the current registration, so a stale instance cannot remove a newer one. */
RegistrationToken setPhoenixSelfCallHandler(Handler handler);
bool clearPhoenixSelfCallHandler(RegistrationToken token);
RegistrationToken setPhoenixSelfCallAuthorizer(Authorizer authorizer);
bool clearPhoenixSelfCallAuthorizer(RegistrationToken token);

bool phoenixSelfCallHandlerInstalled();
bool phoenixSelfCallAuthorizerInstalled();
int phoenixSelfCallDepth(); /* current thread's nesting depth (0 = top level) */

/* -------------------------------------------------------------------------
 * Implementation (inline, header-only; see the integration note above).
 * All state accessors are inline functions with function-local statics, so
 * there is exactly one registration slot / depth counter / sequence per
 * process even though every including TU sees the definitions.
 * ------------------------------------------------------------------------- */
namespace detail {

inline std::mutex &registrationMu() {
    static std::mutex mu;
    return mu;
}

inline Handler &handlerSlot() {
    static Handler handler;
    return handler;
}

inline Authorizer &authorizerSlot() {
    static Authorizer authorizer;
    return authorizer;
}

inline RegistrationToken &handlerGeneration() {
    static RegistrationToken token = 0;
    return token;
}

inline RegistrationToken &authorizerGeneration() {
    static RegistrationToken token = 0;
    return token;
}

inline std::atomic<std::uint64_t> &sessionSequence() {
    static std::atomic<std::uint64_t> seq{0};
    return seq;
}

inline thread_local int t_selfCallDepth = 0;

struct DepthGuard {
    explicit DepthGuard(int next) : previous(t_selfCallDepth) {
        t_selfCallDepth = next;
    }
    ~DepthGuard() { t_selfCallDepth = previous; }
    DepthGuard(const DepthGuard &) = delete;
    DepthGuard &operator=(const DepthGuard &) = delete;
    int previous;
};

inline std::string sanitizeSegment(const std::string &raw, size_t maxLen) {
    std::string out;
    out.reserve(std::min(raw.size(), maxLen));
    for (unsigned char ch : raw) {
        if (out.size() >= maxLen) break;
        if (std::isalnum(ch) || ch == '-' || ch == '_') {
            out.push_back(static_cast<char>(ch));
        } else if (ch == ':' || ch == '/' || ch == ' ') {
            out.push_back('_');
        }
    }
    return out;
}

class PhoenixSelfCallModule final : public IPhoenixSelfCall {
public:
    bool authorized(const SelfCallRequest &request) const override {
        Authorizer authorizer;
        {
            std::lock_guard<std::mutex> lk(registrationMu());
            authorizer = authorizerSlot();
        }
        if (!authorizer) return false; /* fail closed */
        try {
            return authorizer(request);
        } catch (...) {
            return false;
        }
    }

    SelfCallResult invoke(const SelfCallRequest &request) override {
        SelfCallResult res;
        res.meta = json{{"module", "phoenix-self-call"}, {"nested", true}};

        /* Fail closed before anything else: an unauthenticated request must
           not learn whether a handler is installed or whether the text is
           well-formed, and must never reach the nested handler. */
        if (!authorized(request)) {
            res.error = "unauthorized";
            res.meta["error"] = res.error;
            return res;
        }

        if (request.text.empty()) {
            res.error = "empty-text";
            res.meta["error"] = res.error;
            return res;
        }

        Handler handler;
        {
            std::lock_guard<std::mutex> lk(registrationMu());
            handler = handlerSlot();
        }
        if (!handler) {
            res.error = "no-handler";
            res.meta["error"] = res.error;
            return res;
        }

        int limit = std::max(1, std::min(request.maxDepth, 4));
        const int depth = t_selfCallDepth + 1;
        if (depth > limit) {
            res.error = "recursion-limit";
            res.meta["error"] = res.error;
            res.meta["depth"] = depth;
            res.meta["maxDepth"] = limit;
            return res;
        }

        const std::uint64_t seq = ++sessionSequence();
        const std::string parent = sanitizeSegment(request.sessionId, 48);
        SelfCallRequest nestedRequest = request;
        /* Keep credentials out of the option bag; authToken stays on the
           request because a trusted handler re-invoking with a copy of the
           request still has to pass the authorizer for recursion. */
        if (nestedRequest.options.is_object()) {
            nestedRequest.options.erase("__selfCallToken");
            nestedRequest.options.erase("authToken");
        }
        nestedRequest.isolatedSessionId =
            std::string("selfcall:") + (parent.empty() ? "anon" : parent) + ":" +
            std::to_string(seq);

        DepthGuard guard(depth);
        res.handled = true;
        res.meta["depth"] = depth;
        res.meta["maxDepth"] = limit;
        res.meta["isolatedSessionId"] = nestedRequest.isolatedSessionId;
        if (!request.purpose.empty()) res.meta["purpose"] = request.purpose;

        json nested;
        try {
            nested = handler(nestedRequest, nestedRequest.options);
        } catch (const std::exception &e) {
            res.error = std::string("handler-exception: ") + e.what();
            res.meta["error"] = res.error;
            return res;
        } catch (...) {
            res.error = "handler-exception";
            res.meta["error"] = res.error;
            return res;
        }
        if (!nested.is_object()) {
            res.error = "handler-non-object";
            res.meta["error"] = res.error;
            return res;
        }

        res.ok = nested.value("ok", false);
        if (nested.contains("result") && !nested["result"].is_null()) {
            res.result = nested["result"];
        }
        if (nested.contains("reply") && nested["reply"].is_string()) {
            res.reply = nested["reply"].get<std::string>();
        } else {
            res.reply = nested.dump();
        }
        if (!res.ok) {
            res.error = nested.value("error", std::string("nested-call-failed"));
            res.meta["error"] = res.error;
        }
        res.meta["nestedOk"] = res.ok;
        return res;
    }
};

} // namespace detail

inline std::shared_ptr<IPhoenixSelfCall> sharedPhoenixSelfCall() {
    static std::shared_ptr<IPhoenixSelfCall> instance =
        std::make_shared<detail::PhoenixSelfCallModule>();
    return instance;
}

inline RegistrationToken setPhoenixSelfCallHandler(Handler handler) {
    std::lock_guard<std::mutex> lk(detail::registrationMu());
    detail::handlerSlot() = std::move(handler);
    return ++detail::handlerGeneration();
}

inline bool clearPhoenixSelfCallHandler(RegistrationToken token) {
    std::lock_guard<std::mutex> lk(detail::registrationMu());
    if (token == 0 || token != detail::handlerGeneration() ||
        !detail::handlerSlot())
        return false;
    detail::handlerSlot() = nullptr;
    return true;
}

inline RegistrationToken setPhoenixSelfCallAuthorizer(Authorizer authorizer) {
    std::lock_guard<std::mutex> lk(detail::registrationMu());
    detail::authorizerSlot() = std::move(authorizer);
    return ++detail::authorizerGeneration();
}

inline bool clearPhoenixSelfCallAuthorizer(RegistrationToken token) {
    std::lock_guard<std::mutex> lk(detail::registrationMu());
    if (token == 0 || token != detail::authorizerGeneration() ||
        !detail::authorizerSlot())
        return false;
    detail::authorizerSlot() = nullptr;
    return true;
}

inline bool phoenixSelfCallHandlerInstalled() {
    std::lock_guard<std::mutex> lk(detail::registrationMu());
    return static_cast<bool>(detail::handlerSlot());
}

inline bool phoenixSelfCallAuthorizerInstalled() {
    std::lock_guard<std::mutex> lk(detail::registrationMu());
    return static_cast<bool>(detail::authorizerSlot());
}

inline int phoenixSelfCallDepth() { return detail::t_selfCallDepth; }

} // namespace phoenix::selfcall
