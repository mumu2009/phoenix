/* phoenix_self_call.cpp - default Phoenix self-call module + factory hookup. */

#include "phoenix_self_call.hpp"

#include "module_mount.hpp"

#include <algorithm>
#include <atomic>
#include <cctype>
#include <mutex>
#include <utility>

namespace phoenix::selfcall {

namespace {

std::mutex &registrationMu() {
    static std::mutex mu;
    return mu;
}

Handler &handlerSlot() {
    static Handler handler;
    return handler;
}

Authorizer &authorizerSlot() {
    static Authorizer authorizer;
    return authorizer;
}

RegistrationToken &handlerGeneration() {
    static RegistrationToken token = 0;
    return token;
}

RegistrationToken &authorizerGeneration() {
    static RegistrationToken token = 0;
    return token;
}

std::atomic<std::uint64_t> &sessionSequence() {
    static std::atomic<std::uint64_t> seq{0};
    return seq;
}

thread_local int t_selfCallDepth = 0;

struct DepthGuard {
    explicit DepthGuard(int next) : previous(t_selfCallDepth) {
        t_selfCallDepth = next;
    }
    ~DepthGuard() { t_selfCallDepth = previous; }
    DepthGuard(const DepthGuard &) = delete;
    DepthGuard &operator=(const DepthGuard &) = delete;
    int previous;
};

std::string sanitizeSegment(const std::string &raw, size_t maxLen) {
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

struct PhoenixSelfCallFactoryRegistrar {
    PhoenixSelfCallFactoryRegistrar() {
        /* install-if-absent: a module_overrides static registration wins
           regardless of static-initialization order. */
        module_mount::ModuleRegistry::instance()
            .installDefaultPhoenixSelfCallFactory(
                []() -> std::shared_ptr<phoenix::selfcall::IPhoenixSelfCall> {
                    return phoenix::selfcall::sharedPhoenixSelfCall();
                });
    }
};

PhoenixSelfCallFactoryRegistrar g_phoenixSelfCallFactoryRegistrar;

} // namespace

std::shared_ptr<IPhoenixSelfCall> sharedPhoenixSelfCall() {
    static std::shared_ptr<IPhoenixSelfCall> instance =
        std::make_shared<PhoenixSelfCallModule>();
    return instance;
}

RegistrationToken setPhoenixSelfCallHandler(Handler handler) {
    std::lock_guard<std::mutex> lk(registrationMu());
    handlerSlot() = std::move(handler);
    return ++handlerGeneration();
}

bool clearPhoenixSelfCallHandler(RegistrationToken token) {
    std::lock_guard<std::mutex> lk(registrationMu());
    if (token == 0 || token != handlerGeneration() || !handlerSlot()) return false;
    handlerSlot() = nullptr;
    return true;
}

RegistrationToken setPhoenixSelfCallAuthorizer(Authorizer authorizer) {
    std::lock_guard<std::mutex> lk(registrationMu());
    authorizerSlot() = std::move(authorizer);
    return ++authorizerGeneration();
}

bool clearPhoenixSelfCallAuthorizer(RegistrationToken token) {
    std::lock_guard<std::mutex> lk(registrationMu());
    if (token == 0 || token != authorizerGeneration() || !authorizerSlot()) return false;
    authorizerSlot() = nullptr;
    return true;
}

bool phoenixSelfCallHandlerInstalled() {
    std::lock_guard<std::mutex> lk(registrationMu());
    return static_cast<bool>(handlerSlot());
}

bool phoenixSelfCallAuthorizerInstalled() {
    std::lock_guard<std::mutex> lk(registrationMu());
    return static_cast<bool>(authorizerSlot());
}

int phoenixSelfCallDepth() { return t_selfCallDepth; }

} // namespace phoenix::selfcall
