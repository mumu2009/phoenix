/* phoenix_self_call_gateway.hpp - additive gateway hook for self-call.
 *
 * v3 integration: the gateway-specific part of the self-call module lives in
 * this header, and GatewayServer only needs a small, additive hook:
 *
 *   #include "phoenix_self_call_gateway.hpp"
 *   phoenix::selfcall::gateway::GatewaySelfCallBinding selfCallBinding_;
 *   selfCallBinding_.install(jwtSecret_, cognitionManager_);
 *   if (!selfCallBinding_.prepareAddonTool(typeLower, toolPayload, result))
 *     return false;
 *
 * No gateway method or member has to be added to the huge
 * 111_class_gatewayserver.inc beyond those hook lines, which keeps the
 * merge with the blocker-repair lane's edits to the same file non-overlapping.
 *
 * Auth / isolation are unchanged in substance:
 *   - credentials are minted only here from the gateway's auth.jwtSecret,
 *     caller-supplied token fields are always stripped, and mint failure is
 *     fail-closed (the call is denied);
 *   - the authorizer verifies an HS256 aud=internal JWT with the same
 *     verifyInternalToken() used before, including exp/subject checks.
 * The only optimization is a small credential cache: a minted token is
 * reused for up to 30 s of its 60 s lifetime, and the verifier may take a
 * fast path only for that exact cached token while it still has >2 s left.
 * Any other token always goes through full verification.
 */
#pragma once

#include <chrono>
#include <mutex>
#include <string>
#include <utility>

#include <nlohmann/json.hpp>

#include "addon.hpp"
#include "auth_internal_token.hpp"
#include "autonomy_stack.hpp"
#include "phoenix_self_call.hpp"

namespace phoenix::selfcall::gateway {

using json = nlohmann::json;

/* Small, self-contained credential cache.  Public so the unit tests can
   exercise mint/verify behaviour without constructing a GatewayServer. */
class SelfCallCredential {
public:
    static constexpr long long kTokenTtlSec = 60;
    static constexpr long long kTokenRefreshSec = 30;
    static constexpr long long kVerifySafetyMarginSec = 2;

    static bool isSelfCallAddonType(const std::string &typeLower) {
        return typeLower == "phoenix" || typeLower == "phoenix-self" ||
               typeLower == "self";
    }

    void configure(const std::string &secret) {
        std::lock_guard<std::mutex> lk(mu_);
        secret_ = secret;
        cachedToken_.clear();
        cachedMintedAt_ = 0;
        cachedExpiresAt_ = 0;
    }

    void clear() {
        std::lock_guard<std::mutex> lk(mu_);
        secret_.clear();
        cachedToken_.clear();
        cachedMintedAt_ = 0;
        cachedExpiresAt_ = 0;
    }

    /* Returns a cached token while it is within the refresh window; otherwise
       mints a fresh HS256 internal token.  Fail closed on empty secret. */
    bool mint(std::string &out) const {
        std::lock_guard<std::mutex> lk(mu_);
        if (secret_.empty()) return false;
        const long long now = nowUnixSec();
        if (!cachedToken_.empty() && now < cachedMintedAt_ + kTokenRefreshSec &&
            now + kVerifySafetyMarginSec < cachedExpiresAt_) {
            out = cachedToken_;
            return true;
        }
        std::string token;
        std::string error;
        if (!phoenix::auth::createInternalToken(secret_, kTokenTtlSec,
                                                "gateway-self-call", token,
                                                &error)) {
            cachedToken_.clear();
            cachedMintedAt_ = 0;
            cachedExpiresAt_ = 0;
            return false;
        }
        cachedToken_ = token;
        cachedMintedAt_ = now;
        cachedExpiresAt_ = now + kTokenTtlSec;
        out = std::move(token);
        return true;
    }

    /* Full verification for any token except the exact cached one, which is
       accepted only while the recorded expiry (from our own mint) still has a
       safety margin. */
    bool verify(const std::string &token) const {
        std::lock_guard<std::mutex> lk(mu_);
        if (!secret_.empty() && !cachedToken_.empty() &&
            token == cachedToken_ &&
            nowUnixSec() + kVerifySafetyMarginSec < cachedExpiresAt_)
            return true;
        return phoenix::auth::verifyInternalToken(
            token, secret_, phoenix::auth::kInternalAudience, nullptr,
            nullptr);
    }

    /* Addon-tool hook.  For self-call addon types: strip any caller-supplied
       credential, mint (or reuse) the gateway credential, and fail closed on
       mint error with result.meta set.  Non-self-call types are untouched. */
    bool prepareAddonTool(const std::string &typeLower, json &toolPayload,
                          addon::AddonResult &result) const {
        if (!isSelfCallAddonType(typeLower)) return true;
        if (toolPayload.is_object()) {
            toolPayload.erase("__selfCallToken");
            toolPayload.erase("authToken");
        }
        std::string token;
        if (!mint(token)) {
            result.meta = json{{"addon", "phoenix"},
                               {"ok", false},
                               {"error", "token-mint-failed"}};
            return false;
        }
        toolPayload["__selfCallToken"] = token;
        return true;
    }

private:
    static long long nowUnixSec() {
        return std::chrono::duration_cast<std::chrono::seconds>(
                   std::chrono::system_clock::now().time_since_epoch())
            .count();
    }

    mutable std::mutex mu_;
    std::string secret_;
    mutable std::string cachedToken_;
    mutable long long cachedMintedAt_{0};
    mutable long long cachedExpiresAt_{0};
};

/* The nested Phoenix operation behind IPhoenixSelfCall.  Runs the same
   observe -> iterate cognition pipeline the chat path uses, but on the
   module-generated isolated session/scope, so the caller's memory scope is
   never touched.  Returns the real iterate result plus a text reply. */
inline json cognitionSelfCallHandler(autonomy::CognitionAutonomyManager &cognitionManager,
                                     const SelfCallRequest &request,
                                     const json &options) {
    (void)options;
    const std::string scope = request.isolatedSessionId;
    if (scope.empty())
        return json{{"ok", false}, {"error", "missing-isolated-session"}};
    json observePayload{{"sessionId", scope},
                        {"contextTag", scope},
                        {"memoryKind", "chat"},
                        {"reply", request.text},
                        {"autonomySource", "phoenix-self-call"}};
    json worldState{{"graphContext", ""}};
    json observed = cognitionManager.observe(observePayload, worldState);
    json iteratePayload{{"sessionId", scope},
                        {"contextTag", scope},
                        {"memoryKind", "chat"},
                        {"userPrompt", request.text},
                        {"graphContext", ""}};
    json iterated = cognitionManager.iterate(iteratePayload, worldState);
    json nestedResult = iterated.value("result", json::object());
    const bool ok = observed.value("ok", false) && iterated.value("ok", false);
    json out{{"ok", ok}, {"result", nestedResult}, {"reply", nestedResult.dump()}};
    if (!ok)
        out["error"] = iterated.value(
            "error", observed.value("error", std::string("self-call failed")));
    out["handler"] = "gateway-cognition";
    return out;
}

/* RAII binding owned by the gateway: installs handler + authorizer, clears
   them on destruction (generation-checked, so a stale instance cannot clear a
   newer registration).  The authorizer delegates to the credential cache. */
class GatewaySelfCallBinding {
public:
    GatewaySelfCallBinding() = default;
    ~GatewaySelfCallBinding() { clear(); }
    GatewaySelfCallBinding(const GatewaySelfCallBinding &) = delete;
    GatewaySelfCallBinding &operator=(const GatewaySelfCallBinding &) = delete;

    void install(const std::string &jwtSecret,
                 autonomy::CognitionAutonomyManager &cognitionManager) {
        clear();
        credential_.configure(jwtSecret);
        handlerToken_ = setPhoenixSelfCallHandler(
            [&cognitionManager](const SelfCallRequest &request,
                                const json &options) {
                return cognitionSelfCallHandler(cognitionManager, request,
                                                options);
            });
        authorizerToken_ = setPhoenixSelfCallAuthorizer(
            [this](const SelfCallRequest &request) {
                return credential_.verify(request.authToken);
            });
    }

    void clear() {
        if (handlerToken_ != 0) {
            clearPhoenixSelfCallHandler(handlerToken_);
            handlerToken_ = 0;
        }
        if (authorizerToken_ != 0) {
            clearPhoenixSelfCallAuthorizer(authorizerToken_);
            authorizerToken_ = 0;
        }
        credential_.clear();
    }

    bool prepareAddonTool(const std::string &typeLower, json &toolPayload,
                          addon::AddonResult &result) const {
        return credential_.prepareAddonTool(typeLower, toolPayload, result);
    }

private:
    SelfCallCredential credential_;
    RegistrationToken handlerToken_{0};
    RegistrationToken authorizerToken_{0};
};

} // namespace phoenix::selfcall::gateway
