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
 */
#pragma once

#include <cstdint>
#include <functional>
#include <memory>
#include <string>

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

} // namespace phoenix::selfcall
