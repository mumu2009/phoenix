/* phoenix_self_addon.hpp - "phoenix" addon: Phoenix calls itself as a module.
 *
 * Header-only (v3): the addon implementation lives here so the shared
 * compile.bat / compile_gtest.bat source lists do not need a self-call addon
 * entry.  builtin_registry.cpp still calls createPhoenixSelfAddon() unchanged.
 */

#pragma once

#include <algorithm>
#include <cctype>
#include <memory>
#include <string>
#include <utility>

#include "../addon.hpp"
#include "../module_mount.hpp"
#include "../phoenix_config.hpp"
#include "../phoenix_self_call.hpp"

namespace addon::builtins {

namespace detail {

using json = nlohmann::json;

inline std::string lowerCopy(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(),
                   [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
    return value;
}

class PhoenixSelfAddon final : public Addon {
public:
    explicit PhoenixSelfAddon(std::string name) : name_(std::move(name)) {}

    std::string name() const override { return name_; }
    std::string type() const override { return "phoenix"; }

    /* Never offer itself: a self-call must be an explicit request, so the
       offer/contribute broadcast cannot recurse into Phoenix by accident. */
    float consider(const json &) const override { return 0.f; }

    AddonResult handle(const std::string &text, const json &payload) override {
        AddonResult out;
        if (!payload.is_object())
            return out;
        const std::string addonType =
            lowerCopy(payload.value("__addonType", std::string()));
        /* Only an explicit phoenix request is handled.  An untagged addon run
           must not turn every utterance into a self-call. */
        if (addonType != "phoenix" && addonType != "phoenix-self" &&
            addonType != "self")
            return out;

        auto module = module_mount::createPhoenixSelfCall();
        if (!module) {
            out.handled = true;
            out.reply = "phoenix self-call module unavailable";
            out.meta = json{{"addon", "phoenix"},
                            {"ok", false},
                            {"error", "module-unavailable"}};
            return out;
        }

        phoenix::selfcall::SelfCallRequest request;
        request.text = text;
        request.sessionId = payload.value("sessionId", std::string());
        request.purpose = payload.value("purpose", std::string("self-call"));
        /* Only the gateway-injected internal credential is trusted.  A
           caller-supplied "authToken" field is never promoted to a credential;
           the gateway strips caller credentials and mints __selfCallToken. */
        request.authToken = payload.value("__selfCallToken", std::string());
        request.maxDepth = std::max(
            1, std::min(4, phoenix::cfgOr<int>("addons.phoenixSelfCall.maxDepth", 1)));
        request.options = payload;
        /* Keep the credential out of the handler's option bag. */
        if (request.options.is_object()) {
            request.options.erase("__selfCallToken");
            request.options.erase("authToken");
        }

        phoenix::selfcall::SelfCallResult result = module->invoke(request);

        out.handled = true;
        out.reply = result.reply;
        out.meta = result.meta.is_object() ? result.meta : json::object();
        out.meta["addon"] = "phoenix";
        out.meta["ok"] = result.ok;
        if (!result.error.empty()) out.meta["error"] = result.error;
        if (result.result.is_object() || result.result.is_array())
            out.meta["result"] = result.result;
        return out;
    }

private:
    std::string name_;
};

} // namespace detail

/* Builtin addon (type "phoenix") that routes an explicit addon request through
   module_mount::createPhoenixSelfCall() -> phoenix::selfcall::IPhoenixSelfCall.
   It never self-offers (consider() == 0): self-calls are explicit only. */
inline std::shared_ptr<Addon> createPhoenixSelfAddon(const std::string &name) {
    return std::make_shared<detail::PhoenixSelfAddon>(
        name.empty() ? std::string("phoenix") : name);
}

} // namespace addon::builtins
