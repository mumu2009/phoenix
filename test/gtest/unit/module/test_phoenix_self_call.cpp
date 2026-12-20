#include <gtest/gtest.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstddef>
#include <memory>
#include <mutex>
#include <set>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#include "addon.hpp"
#include "addons/builtin_registry.hpp"
#include "addons/phoenix_self_addon.hpp"
#include "auth_internal_token.hpp"
#include "autonomy_stack.hpp"
#include "module_mount.hpp"
#include "phoenix_self_call.hpp"
#include "phoenix_self_call_gateway.hpp"

using json = nlohmann::json;
using phoenix::selfcall::SelfCallRequest;
using phoenix::selfcall::SelfCallResult;

namespace {

class PhoenixSelfCallTest : public ::testing::Test {
protected:
  void SetUp() override {
    // null handler/authorizer: fail closed between tests.
    phoenix::selfcall::setPhoenixSelfCallHandler(nullptr);
    phoenix::selfcall::setPhoenixSelfCallAuthorizer(nullptr);
  }
  void TearDown() override {
    phoenix::selfcall::setPhoenixSelfCallHandler(nullptr);
    phoenix::selfcall::setPhoenixSelfCallAuthorizer(nullptr);
  }
};

} // namespace

TEST(ModuleFactoryRegistry, SelfCallFactoryRegisteredAndPresenceExposed) {
  auto &registry = module_mount::ModuleRegistry::instance();
  const json presence = registry.factoryPresence();
  ASSERT_TRUE(presence.contains("phoenixSelfCall"));
  EXPECT_TRUE(presence["phoenixSelfCall"].get<bool>());
  auto module = module_mount::createPhoenixSelfCall();
  ASSERT_NE(module, nullptr);
}

TEST(ModuleFactoryRegistry, InstallDefaultDoesNotOverwriteExistingFactory) {
  auto &registry = module_mount::ModuleRegistry::instance();
  const auto saved = registry.phoenixSelfCallFactory();

  int existingCalls = 0;
  registry.setPhoenixSelfCallFactory(
      [&existingCalls]() -> std::shared_ptr<phoenix::selfcall::IPhoenixSelfCall> {
        ++existingCalls;
        return phoenix::selfcall::sharedPhoenixSelfCall();
      });
  registry.installDefaultPhoenixSelfCallFactory(
      []() -> std::shared_ptr<phoenix::selfcall::IPhoenixSelfCall> {
        return nullptr;
      });
  auto factory = registry.phoenixSelfCallFactory();
  ASSERT_TRUE(static_cast<bool>(factory));
  EXPECT_NE(factory(), nullptr);
  EXPECT_EQ(existingCalls, 1);

  registry.setPhoenixSelfCallFactory(saved);
}

TEST_F(PhoenixSelfCallTest, UnauthorizedSelfCallDoesNoWork) {
  auto module = module_mount::createPhoenixSelfCall();
  ASSERT_NE(module, nullptr);

  bool handlerCalled = false;
  phoenix::selfcall::setPhoenixSelfCallHandler(
      [&handlerCalled](const SelfCallRequest &, const json &) {
        handlerCalled = true;
        return json{{"ok", true}, {"reply", "should-not-run"}};
      });

  SelfCallRequest request;
  request.text = "ping";

  // No authorizer installed => fail closed.
  SelfCallResult res = module->invoke(request);
  EXPECT_FALSE(res.ok);
  EXPECT_FALSE(res.handled);
  EXPECT_EQ(res.error, "unauthorized");
  EXPECT_FALSE(handlerCalled);

  // Authorizer installed but token rejected.
  phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &r) { return r.authToken == "good-token"; });
  request.authToken = "bad-token";
  res = module->invoke(request);
  EXPECT_FALSE(res.ok);
  EXPECT_FALSE(res.handled);
  EXPECT_EQ(res.error, "unauthorized");
  EXPECT_FALSE(handlerCalled);
}

TEST_F(PhoenixSelfCallTest, NestedInvocationReturnsRealResultOnIsolatedScope) {
  auto module = module_mount::createPhoenixSelfCall();
  ASSERT_NE(module, nullptr);

  std::string seenScope;
  std::string seenText;
  phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &r) { return r.authToken == "good-token"; });
  phoenix::selfcall::setPhoenixSelfCallHandler(
      [&](const SelfCallRequest &r, const json &) {
        seenScope = r.isolatedSessionId;
        seenText = r.text;
        return json{{"ok", true},
                    {"reply", std::string("nested:") + r.text},
                    {"result", json{{"isolated", r.isolatedSessionId}}}};
      });

  SelfCallRequest request;
  request.text = "ping";
  request.sessionId = "caller-session";
  request.authToken = "good-token";

  SelfCallResult res = module->invoke(request);
  ASSERT_TRUE(res.ok) << res.error;
  EXPECT_TRUE(res.handled);
  EXPECT_EQ(res.reply, "nested:ping");
  EXPECT_EQ(seenText, "ping");
  EXPECT_NE(seenScope, "caller-session");
  EXPECT_EQ(seenScope.rfind("selfcall:caller-session:", 0), 0u);
  EXPECT_EQ(res.result.value("isolated", std::string()), seenScope);
  EXPECT_EQ(res.meta.value("depth", 0), 1);
  EXPECT_EQ(res.meta.value("isolatedSessionId", std::string()), seenScope);
  EXPECT_EQ(phoenix::selfcall::phoenixSelfCallDepth(), 0);
}

TEST_F(PhoenixSelfCallTest, RecursionIsBoundedByMaxDepth) {
  auto module = module_mount::createPhoenixSelfCall();
  ASSERT_NE(module, nullptr);
  phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &r) { return r.authToken == "good-token"; });

  int handlerCalls = 0;
  phoenix::selfcall::setPhoenixSelfCallHandler(
      [&](const SelfCallRequest &r, const json &) -> json {
        ++handlerCalls;
        if (phoenix::selfcall::phoenixSelfCallDepth() >= 2) {
          return json{{"ok", true}, {"reply", "leaf"}};
        }
        SelfCallRequest nested = r;
        SelfCallResult inner = module->invoke(nested);
        json out{{"ok", inner.ok},
                 {"reply", inner.reply},
                 {"result", inner.meta}};
        if (!inner.error.empty()) out["error"] = inner.error;
        return out;
      });

  SelfCallRequest request;
  request.text = "recurse";
  request.authToken = "good-token";
  request.maxDepth = 1;

  SelfCallResult denied = module->invoke(request);
  EXPECT_FALSE(denied.ok);
  EXPECT_EQ(denied.error, "recursion-limit");
  EXPECT_EQ(handlerCalls, 1);
  EXPECT_EQ(denied.meta.value("depth", 0), 1);
  EXPECT_EQ(phoenix::selfcall::phoenixSelfCallDepth(), 0);

  handlerCalls = 0;
  request.maxDepth = 2;
  SelfCallResult allowed = module->invoke(request);
  ASSERT_TRUE(allowed.ok) << allowed.error;
  EXPECT_EQ(allowed.reply, "leaf");
  EXPECT_EQ(handlerCalls, 2);
  EXPECT_EQ(phoenix::selfcall::phoenixSelfCallDepth(), 0);
}

TEST_F(PhoenixSelfCallTest, NestedCognitionPipelineReturnsRealIterateResult) {
  auto module = module_mount::createPhoenixSelfCall();
  ASSERT_NE(module, nullptr);
  auto cognition = std::make_shared<autonomy::CognitionAutonomyManager>();

  phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &r) { return r.authToken == "good-token"; });
  phoenix::selfcall::setPhoenixSelfCallHandler(
      [cognition](const SelfCallRequest &r, const json &) {
        const std::string scope = r.isolatedSessionId;
        const json worldState{{"graphContext", ""}};
        const json observePayload{{"sessionId", scope},
                                  {"contextTag", scope},
                                  {"memoryKind", "chat"},
                                  {"reply", r.text},
                                  {"autonomySource", "unit-test-self-call"}};
        const json observed = cognition->observe(observePayload, worldState);
        const json iteratePayload{{"sessionId", scope},
                                  {"contextTag", scope},
                                  {"memoryKind", "chat"},
                                  {"userPrompt", r.text},
                                  {"graphContext", ""}};
        const json iterated = cognition->iterate(iteratePayload, worldState);
        json out{{"ok", observed.value("ok", false) &&
                            iterated.value("ok", false)},
                 {"result", iterated.value("result", json::object())}};
        if (!out["ok"].get<bool>())
          out["error"] = "nested-cognition-failed";
        out["reply"] = out["result"].dump();
        return out;
      });

  SelfCallRequest request;
  request.text = "how do I compile phoenix";
  request.sessionId = "outer-session";
  request.authToken = "good-token";

  SelfCallResult res = module->invoke(request);
  ASSERT_TRUE(res.ok) << res.error;
  ASSERT_TRUE(res.result.is_object());
  EXPECT_TRUE(res.result.contains("sessions"));
  EXPECT_TRUE(res.result.contains("memoryScope"));
  const std::string memoryScope = res.result.value("memoryScope", std::string());
  EXPECT_EQ(memoryScope.rfind("chat:selfcall:outer-session:", 0), 0u)
      << memoryScope;
  ASSERT_TRUE(res.result["sessions"].is_array());
  EXPECT_FALSE(res.result["sessions"].empty());
  EXPECT_NE(res.reply, "{}");
  // The nested scope is fresh, never the caller's own scope.
  EXPECT_NE(memoryScope, "chat:outer-session");
  EXPECT_EQ(phoenix::selfcall::phoenixSelfCallDepth(), 0);
}

TEST_F(PhoenixSelfCallTest, AddonRoutesExplicitPhoenixRequestThroughModuleFactory) {
  auto mgr = addon::createDefaultAddons();
  ASSERT_TRUE(mgr);

  const json listed = mgr->listAddons();
  bool foundPhoenix = false;
  for (const auto &entry : listed) {
    if (entry.value("name", std::string()) == "phoenix") {
      foundPhoenix = true;
      EXPECT_EQ(entry.value("type", std::string()), "phoenix");
    }
  }
  EXPECT_TRUE(foundPhoenix);

  int handlerCalls = 0;
  phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &r) { return r.authToken == "good-token"; });
  phoenix::selfcall::setPhoenixSelfCallHandler(
      [&handlerCalls](const SelfCallRequest &r, const json &) {
        ++handlerCalls;
        return json{{"ok", true},
                    {"reply", std::string("addon-nested:") + r.text},
                    {"result", json{{"echo", r.text}}}};
      });

  // Explicit phoenix request with the gateway-style injected token.
  addon::AddonResult ok = mgr->run(
      "hello self",
      json{{"__addonType", "phoenix"},
           {"__selfCallToken", "good-token"},
           {"sessionId", "chat-session"}});
  ASSERT_TRUE(ok.handled);
  EXPECT_TRUE(ok.meta.value("ok", false));
  EXPECT_EQ(ok.reply, "addon-nested:hello self");
  EXPECT_EQ(ok.meta.value("addon", std::string()), "phoenix");
  EXPECT_EQ(handlerCalls, 1);

  // No token => the module's authorizer rejects; the handler is not called.
  addon::AddonResult denied =
      mgr->run("hello self", json{{"__addonType", "phoenix"}});
  EXPECT_TRUE(denied.handled);
  EXPECT_FALSE(denied.meta.value("ok", true));
  EXPECT_EQ(denied.meta.value("error", std::string()), "unauthorized");
  EXPECT_EQ(handlerCalls, 1);

  // Untagged manager run must not turn arbitrary text into a self-call.
  addon::AddonResult untagged = mgr->run("just math please 1+1", json::object());
  EXPECT_EQ(handlerCalls, 1);
  EXPECT_TRUE(untagged.meta.value("addon", std::string()) != "phoenix");
}

/* ---------------------------------------------------------------------------
 * v2 independent hardening tests
 * ------------------------------------------------------------------------- */

namespace {

template <typename Factory>
void expectInstallIfAbsent(module_mount::ModuleRegistry &registry,
                           const char *key,
                           Factory (module_mount::ModuleRegistry::*getter)() const,
                           void (module_mount::ModuleRegistry::*setter)(Factory),
                           void (module_mount::ModuleRegistry::*installer)(Factory)) {
  const Factory saved = (registry.*getter)();
  int existingCalls = 0;
  int fallbackCalls = 0;
  Factory existing = [&existingCalls](auto &&...) -> std::nullptr_t {
    ++existingCalls;
    return nullptr;
  };
  Factory fallback = [&fallbackCalls](auto &&...) -> std::nullptr_t {
    ++fallbackCalls;
    return nullptr;
  };

  // An existing (override) factory is never overwritten.
  (registry.*setter)(existing);
  (registry.*installer)(fallback);
  auto current = (registry.*getter)();
  ASSERT_TRUE(static_cast<bool>(current)) << key;
  EXPECT_EQ(current.target_type(), existing.target_type()) << key;
  EXPECT_TRUE(registry.factoryPresence().value(key, false)) << key;

  // An empty slot is filled by the default installer.
  (registry.*setter)(Factory{});
  EXPECT_FALSE(registry.factoryPresence().value(key, true)) << key;
  (registry.*installer)(fallback);
  current = (registry.*getter)();
  ASSERT_TRUE(static_cast<bool>(current)) << key;
  EXPECT_EQ(current.target_type(), fallback.target_type()) << key;
  EXPECT_TRUE(registry.factoryPresence().value(key, false)) << key;

  (void)existingCalls;
  (void)fallbackCalls;
  (registry.*setter)(saved);
}

} // namespace

TEST(ModuleFactoryRegistry, AllTenSlotsPresenceAndInstallIfAbsent) {
  auto &registry = module_mount::ModuleRegistry::instance();
  const json presence = registry.factoryPresence();
  ASSERT_TRUE(presence.is_object());
  EXPECT_EQ(presence.size(), 10u);
  for (const char *key :
       {"redisSynchronizer", "studyEngine", "snapshotManager",
        "personaForestAverager", "sparkArray", "reinforcementLearner",
        "adversarialLearner", "gnnGaLearner", "gatewayServer",
        "phoenixSelfCall"})
    EXPECT_TRUE(presence.contains(key)) << key;

  using R = module_mount::ModuleRegistry;
  expectInstallIfAbsent<module_mount::RedisSynchronizerFactory>(
      registry, "redisSynchronizer", &R::redisSynchronizerFactory,
      &R::setRedisSynchronizerFactory,
      &R::installDefaultRedisSynchronizerFactory);
  expectInstallIfAbsent<module_mount::StudyEngineFactory>(
      registry, "studyEngine", &R::studyEngineFactory,
      &R::setStudyEngineFactory, &R::installDefaultStudyEngineFactory);
  expectInstallIfAbsent<module_mount::SnapshotManagerFactory>(
      registry, "snapshotManager", &R::snapshotManagerFactory,
      &R::setSnapshotManagerFactory,
      &R::installDefaultSnapshotManagerFactory);
  expectInstallIfAbsent<module_mount::PersonaForestAveragerFactory>(
      registry, "personaForestAverager", &R::personaForestAveragerFactory,
      &R::setPersonaForestAveragerFactory,
      &R::installDefaultPersonaForestAveragerFactory);
  expectInstallIfAbsent<module_mount::SparkArrayFactory>(
      registry, "sparkArray", &R::sparkArrayFactory,
      &R::setSparkArrayFactory, &R::installDefaultSparkArrayFactory);
  expectInstallIfAbsent<module_mount::ReinforcementLearnerFactory>(
      registry, "reinforcementLearner", &R::reinforcementLearnerFactory,
      &R::setReinforcementLearnerFactory,
      &R::installDefaultReinforcementLearnerFactory);
  expectInstallIfAbsent<module_mount::AdversarialLearnerFactory>(
      registry, "adversarialLearner", &R::adversarialLearnerFactory,
      &R::setAdversarialLearnerFactory,
      &R::installDefaultAdversarialLearnerFactory);
  expectInstallIfAbsent<module_mount::GnnGaLearnerFactory>(
      registry, "gnnGaLearner", &R::gnnGaLearnerFactory,
      &R::setGnnGaLearnerFactory, &R::installDefaultGnnGaLearnerFactory);
  expectInstallIfAbsent<module_mount::GatewayServerFactory>(
      registry, "gatewayServer", &R::gatewayServerFactory,
      &R::setGatewayServerFactory,
      &R::installDefaultGatewayServerFactory);
  expectInstallIfAbsent<module_mount::PhoenixSelfCallFactory>(
      registry, "phoenixSelfCall", &R::phoenixSelfCallFactory,
      &R::setPhoenixSelfCallFactory,
      &R::installDefaultPhoenixSelfCallFactory);

  // The built-in self-call factory must still be usable after the round-trip.
  auto module = module_mount::createPhoenixSelfCall();
  EXPECT_NE(module, nullptr);
}

TEST(ModuleFactoryRegistry, RegistrationTokensAreGenerationChecked) {
  using namespace phoenix::selfcall;
  (void)setPhoenixSelfCallHandler(nullptr);
  (void)setPhoenixSelfCallAuthorizer(nullptr);

  const RegistrationToken h1 = setPhoenixSelfCallHandler(
      [](const SelfCallRequest &, const json &) { return json::object(); });
  const RegistrationToken h2 = setPhoenixSelfCallHandler(
      [](const SelfCallRequest &, const json &) { return json::object(); });
  EXPECT_NE(h1, h2);
  EXPECT_FALSE(clearPhoenixSelfCallHandler(0));
  EXPECT_FALSE(clearPhoenixSelfCallHandler(h1)); // stale token
  EXPECT_TRUE(phoenixSelfCallHandlerInstalled());
  EXPECT_TRUE(clearPhoenixSelfCallHandler(h2));
  EXPECT_FALSE(phoenixSelfCallHandlerInstalled());
  EXPECT_FALSE(clearPhoenixSelfCallHandler(h2)); // already cleared

  const RegistrationToken a1 = setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &) { return false; });
  const RegistrationToken a2 = setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &) { return false; });
  EXPECT_NE(a1, a2);
  EXPECT_FALSE(clearPhoenixSelfCallAuthorizer(0));
  EXPECT_FALSE(clearPhoenixSelfCallAuthorizer(a1));
  EXPECT_TRUE(phoenixSelfCallAuthorizerInstalled());
  EXPECT_TRUE(clearPhoenixSelfCallAuthorizer(a2));
  EXPECT_FALSE(phoenixSelfCallAuthorizerInstalled());
  EXPECT_FALSE(clearPhoenixSelfCallAuthorizer(a2));
}

TEST_F(PhoenixSelfCallTest, UnauthenticatedNeverProbesHandlerOrText) {
  auto module = module_mount::createPhoenixSelfCall();
  ASSERT_NE(module, nullptr);

  // No handler, no authorizer => unauthorized (not "no-handler").
  SelfCallRequest request;
  request.text = "ping";
  SelfCallResult res = module->invoke(request);
  EXPECT_FALSE(res.ok);
  EXPECT_FALSE(res.handled);
  EXPECT_EQ(res.error, "unauthorized");

  // Handler installed, empty text, still no authorizer => unauthorized.
  int calls = 0;
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [&calls](const SelfCallRequest &, const json &) {
        ++calls;
        return json{{"ok", true}};
      });
  request.text.clear();
  res = module->invoke(request);
  EXPECT_FALSE(res.ok);
  EXPECT_FALSE(res.handled);
  EXPECT_EQ(res.error, "unauthorized");
  EXPECT_EQ(calls, 0);

  // Authorizer installed, handler removed => no-handler only after auth.
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(nullptr);
  (void)phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &) { return true; });
  request.text = "ping";
  res = module->invoke(request);
  EXPECT_FALSE(res.ok);
  EXPECT_FALSE(res.handled);
  EXPECT_EQ(res.error, "no-handler");

  // Authorizer installed, empty text => empty-text (auth passed first).
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [&calls](const SelfCallRequest &, const json &) {
        ++calls;
        return json{{"ok", true}};
      });
  request.text.clear();
  res = module->invoke(request);
  EXPECT_FALSE(res.ok);
  EXPECT_EQ(res.error, "empty-text");
  EXPECT_EQ(calls, 0);
}

TEST_F(PhoenixSelfCallTest, AuthorizerExceptionFailsClosed) {
  auto module = module_mount::createPhoenixSelfCall();
  int calls = 0;
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [&calls](const SelfCallRequest &, const json &) {
        ++calls;
        return json{{"ok", true}};
      });
  (void)phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &) -> bool {
        throw std::runtime_error("authorizer exploded");
      });
  SelfCallRequest request;
  request.text = "ping";
  request.authToken = "anything";
  SelfCallResult res = module->invoke(request);
  EXPECT_FALSE(res.ok);
  EXPECT_FALSE(res.handled);
  EXPECT_EQ(res.error, "unauthorized");
  EXPECT_EQ(calls, 0);
  EXPECT_EQ(phoenix::selfcall::phoenixSelfCallDepth(), 0);
}

TEST_F(PhoenixSelfCallTest, InternalTokenAuthRejectsMalformedTamperedAndExpired) {
  auto module = module_mount::createPhoenixSelfCall();
  ASSERT_NE(module, nullptr);
  const std::string secret = "unit-test-selfcall-secret";
  (void)phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [secret](const SelfCallRequest &r) {
        std::string subject;
        std::string error;
        return phoenix::auth::verifyInternalToken(
            r.authToken, secret, phoenix::auth::kInternalAudience, &subject,
            &error);
      });
  int calls = 0;
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [&calls](const SelfCallRequest &r, const json &) {
        ++calls;
        return json{{"ok", true}, {"reply", "token-ok:" + r.text}};
      });

  SelfCallRequest request;
  request.text = "ping";
  std::string valid;
  std::string err;
  ASSERT_TRUE(phoenix::auth::createInternalToken(secret, 60, "tester", valid,
                                                 &err))
      << err;
  request.authToken = valid;
  SelfCallResult res = module->invoke(request);
  ASSERT_TRUE(res.ok) << res.error;
  EXPECT_EQ(calls, 1);

  std::string wrongSecret;
  ASSERT_TRUE(phoenix::auth::createInternalToken("other-secret", 60, "tester",
                                                 wrongSecret, &err));
  long long nowSec =
      std::chrono::duration_cast<std::chrono::seconds>(
          std::chrono::system_clock::now().time_since_epoch())
          .count();
  std::string expired;
  ASSERT_TRUE(phoenix::auth::createInternalToken(
      secret, 60, "tester", expired, &err, nowSec - 3600));
  std::string tampered = valid;
  const size_t dot = tampered.rfind('.');
  ASSERT_NE(dot, std::string::npos);
  tampered[dot - 3] = (tampered[dot - 3] == 'A') ? 'B' : 'A';

  const std::string algNone =
      "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."
      "eyJhdWQiOiJpbnRlcm5hbCIsImV4cCI6OTk5OTk5OTk5OSwic3ViIjoieCJ9.";

  for (const std::string &bad :
       {std::string(), std::string("not-a-jwt"), std::string("a.b"),
        expired, wrongSecret, tampered, algNone}) {
    request.authToken = bad;
    SelfCallResult denied = module->invoke(request);
    EXPECT_FALSE(denied.ok) << bad;
    EXPECT_FALSE(denied.handled) << bad;
    EXPECT_EQ(denied.error, "unauthorized") << bad;
  }
  EXPECT_EQ(calls, 1);
}

TEST_F(PhoenixSelfCallTest, DepthClampAndExceptionRestore) {
  auto module = module_mount::createPhoenixSelfCall();
  ASSERT_NE(module, nullptr);
  (void)phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &) { return true; });

  struct State {
    int calls = 0;
    int maxSeen = 0;
  } state;
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [&](const SelfCallRequest &r, const json &) -> json {
        ++state.calls;
        state.maxSeen =
            std::max(state.maxSeen, phoenix::selfcall::phoenixSelfCallDepth());
        SelfCallResult inner = module->invoke(r);
        if (!inner.ok && inner.error == "recursion-limit")
          return json{{"ok", true}, {"reply", "leaf"},
                      {"result", json{{"limitHit", true}}}};
        json out{{"ok", inner.ok}, {"reply", inner.reply},
                 {"result", inner.meta}};
        if (!inner.error.empty()) out["error"] = inner.error;
        return out;
      });

  SelfCallRequest request;
  request.text = "recurse";

  // maxDepth 0 clamps to 1: only the top-level handler runs.
  state = State{};
  request.maxDepth = 0;
  SelfCallResult res = module->invoke(request);
  ASSERT_TRUE(res.ok) << res.error;
  EXPECT_EQ(state.calls, 1);
  EXPECT_EQ(state.maxSeen, 1);
  EXPECT_EQ(phoenix::selfcall::phoenixSelfCallDepth(), 0);

  // Huge maxDepth clamps to 4.
  state = State{};
  request.maxDepth = 99;
  res = module->invoke(request);
  ASSERT_TRUE(res.ok) << res.error;
  EXPECT_EQ(state.calls, 4);
  EXPECT_EQ(state.maxSeen, 4);
  EXPECT_EQ(phoenix::selfcall::phoenixSelfCallDepth(), 0);

  // Exception at nested depth restores the thread-local depth and allows a
  // subsequent call.
  int throwCalls = 0;
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [&](const SelfCallRequest &r, const json &) -> json {
        ++throwCalls;
        if (phoenix::selfcall::phoenixSelfCallDepth() >= 2)
          throw std::runtime_error("nested-boom");
        SelfCallResult inner = module->invoke(r);
        json out{{"ok", inner.ok}, {"reply", inner.reply}};
        if (!inner.error.empty()) out["error"] = inner.error;
        return out;
      });
  request.maxDepth = 2;
  res = module->invoke(request);
  EXPECT_FALSE(res.ok);
  EXPECT_NE(res.error.find("handler-exception"), std::string::npos) << res.error;
  EXPECT_EQ(throwCalls, 2);
  EXPECT_EQ(phoenix::selfcall::phoenixSelfCallDepth(), 0);

  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [](const SelfCallRequest &, const json &) {
        return json{{"ok", true}, {"reply", "after-throw"}};
      });
  res = module->invoke(request);
  ASSERT_TRUE(res.ok) << res.error;
  EXPECT_EQ(res.reply, "after-throw");
}

TEST_F(PhoenixSelfCallTest, HandlerNonObjectAndNestedFailureAreReported) {
  auto module = module_mount::createPhoenixSelfCall();
  (void)phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &) { return true; });
  SelfCallRequest request;
  request.text = "ping";

  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [](const SelfCallRequest &, const json &) { return json::array({1, 2}); });
  SelfCallResult res = module->invoke(request);
  EXPECT_FALSE(res.ok);
  EXPECT_EQ(res.error, "handler-non-object");
  EXPECT_EQ(phoenix::selfcall::phoenixSelfCallDepth(), 0);

  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [](const SelfCallRequest &, const json &) {
        return json{{"ok", false}, {"error", "nested-rejected"}};
      });
  res = module->invoke(request);
  EXPECT_FALSE(res.ok);
  EXPECT_EQ(res.error, "nested-rejected");
  EXPECT_EQ(res.meta.value("nestedOk", true), false);
}

TEST_F(PhoenixSelfCallTest, ConcurrentCallsGetUniqueIsolatedScopes) {
  auto module = module_mount::createPhoenixSelfCall();
  ASSERT_NE(module, nullptr);
  (void)phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &r) { return r.authToken == "ok"; });

  std::mutex mu;
  std::set<std::string> ids;
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [&](const SelfCallRequest &r, const json &) {
        std::this_thread::sleep_for(std::chrono::microseconds(100));
        {
          std::lock_guard<std::mutex> lk(mu);
          ids.insert(r.isolatedSessionId);
        }
        return json{{"ok", true},
                    {"reply", r.isolatedSessionId},
                    {"result", json{{"isolated", r.isolatedSessionId}}}};
      });

  const int threads = 8;
  const int perThread = 40;
  std::atomic<int> okCalls{0};
  std::vector<std::thread> workers;
  for (int t = 0; t < threads; ++t) {
    workers.emplace_back([&, t]() {
      for (int i = 0; i < perThread; ++i) {
        SelfCallRequest req;
        req.text = "concurrent-" + std::to_string(t) + "-" + std::to_string(i);
        req.sessionId = "shared-caller";
        req.authToken = "ok";
        SelfCallResult res = module->invoke(req);
        if (res.ok && res.handled &&
            res.reply == res.meta.value("isolatedSessionId", std::string()) &&
            res.reply.rfind("selfcall:shared-caller:", 0) == 0)
          ++okCalls;
      }
    });
  }
  for (auto &w : workers)
    w.join();
  EXPECT_EQ(okCalls.load(), threads * perThread);
  EXPECT_EQ(ids.size(), static_cast<size_t>(threads * perThread));
  EXPECT_EQ(phoenix::selfcall::phoenixSelfCallDepth(), 0);
}

TEST_F(PhoenixSelfCallTest, AddonDoesNotTrustCallerSuppliedAuthToken) {
  auto mgr = addon::createDefaultAddons();
  ASSERT_TRUE(mgr);
  int calls = 0;
  (void)phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &r) { return r.authToken == "gateway-minted"; });
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [&calls](const SelfCallRequest &r, const json &) {
        ++calls;
        return json{{"ok", true}, {"reply", "route-ok:" + r.text}};
      });

  // Caller-supplied authToken must not be promoted to a credential.
  addon::AddonResult res =
      mgr->run("hello", json{{"__addonType", "phoenix"},
                             {"authToken", "gateway-minted"}});
  EXPECT_TRUE(res.handled);
  EXPECT_FALSE(res.meta.value("ok", true));
  EXPECT_EQ(res.meta.value("error", std::string()), "unauthorized");
  EXPECT_EQ(calls, 0);

  // The gateway-injected token is accepted; aliases route to the same module.
  for (const char *type : {"phoenix", "phoenix-self", "self"}) {
    res = mgr->run("hello", json{{"__addonType", type},
                                 {"__selfCallToken", "gateway-minted"}});
    ASSERT_TRUE(res.handled) << type;
    EXPECT_TRUE(res.meta.value("ok", false)) << type;
    EXPECT_EQ(res.meta.value("addon", std::string()), "phoenix") << type;
  }
  EXPECT_EQ(calls, 3);

  // The credential must not be visible to the nested handler options.
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [](const SelfCallRequest &r, const json &opts) {
        return json{{"ok", !r.options.contains("__selfCallToken") &&
                             !r.options.contains("authToken") &&
                             !opts.contains("__selfCallToken") &&
                             !opts.contains("authToken")},
                    {"reply", "sanitized"}};
      });
  res = mgr->run("hello", json{{"__addonType", "phoenix"},
                               {"__selfCallToken", "gateway-minted"}});
  EXPECT_TRUE(res.meta.value("ok", false));
  EXPECT_EQ(res.reply, "sanitized");
}

TEST_F(PhoenixSelfCallTest, AddonNeverSelfOffersAndReportsHandlerErrors) {
  auto phoenix = addon::builtins::createBuiltinAddon("phoenix", "phoenix", nullptr);
  ASSERT_NE(phoenix, nullptr);
  EXPECT_EQ(phoenix->type(), "phoenix");
  EXPECT_FLOAT_EQ(phoenix->consider(json{{"text", "please call phoenix"}}), 0.f);
  // Non-object direct payloads are ignored rather than throwing.
  const auto nonObject = phoenix->handle("hello", json::array({1, 2}));
  EXPECT_FALSE(nonObject.handled);

  auto mgr = addon::createDefaultAddons();
  ASSERT_TRUE(mgr);
  /* Use the production offer threshold (default 0.35), not 0.0: at 0.0
     AddonManager::collectOffers() also calls contribute() on every zero-score
     addon, which runs the search addon's real network path (~8 s).  The
     property under test is that the phoenix addon never produces an offer. */
  const auto offers = mgr->collectOffers(
      json{{"text", "call phoenix self-call"}, {"goal", "call phoenix"}});
  for (const auto &offer : offers)
    EXPECT_NE(offer.name, "phoenix");

  (void)phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &) { return true; });
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [](const SelfCallRequest &, const json &) -> json {
        throw std::runtime_error("addon-boom");
      });
  addon::AddonResult res =
      mgr->run("hello", json{{"__addonType", "phoenix"},
                             {"__selfCallToken", "any"}});
  EXPECT_TRUE(res.handled);
  EXPECT_FALSE(res.meta.value("ok", true));
  EXPECT_NE(res.meta.value("error", std::string()).find("handler-exception"),
            std::string::npos);
  EXPECT_EQ(phoenix::selfcall::phoenixSelfCallDepth(), 0);
}

TEST_F(PhoenixSelfCallTest, RepeatedNestedCognitionCallsUseDistinctScopes) {
  auto module = module_mount::createPhoenixSelfCall();
  auto cognition = std::make_shared<autonomy::CognitionAutonomyManager>();
  (void)phoenix::selfcall::setPhoenixSelfCallAuthorizer(
      [](const SelfCallRequest &r) { return r.authToken == "good-token"; });
  (void)phoenix::selfcall::setPhoenixSelfCallHandler(
      [cognition](const SelfCallRequest &r, const json &) {
        const std::string scope = r.isolatedSessionId;
        const json worldState{{"graphContext", ""}};
        const json observed = cognition->observe(
            json{{"sessionId", scope},
                 {"contextTag", scope},
                 {"memoryKind", "chat"},
                 {"reply", r.text},
                 {"autonomySource", "phoenix-self-call-test"}},
            worldState);
        const json iterated = cognition->iterate(
            json{{"sessionId", scope},
                 {"contextTag", scope},
                 {"memoryKind", "chat"},
                 {"userPrompt", r.text},
                 {"graphContext", ""}},
            worldState);
        json out{{"ok", observed.value("ok", false) &&
                            iterated.value("ok", false)},
                 {"result", iterated.value("result", json::object())}};
        if (!out["ok"].get<bool>())
          out["error"] = "nested-cognition-failed";
        out["reply"] = out["result"].dump();
        return out;
      });

  SelfCallRequest request;
  request.text = "explain the module registry";
  request.sessionId = "outer-shared";
  request.authToken = "good-token";

  SelfCallResult first = module->invoke(request);
  ASSERT_TRUE(first.ok) << first.error;
  SelfCallResult second = module->invoke(request);
  ASSERT_TRUE(second.ok) << second.error;

  const std::string scope1 = first.result.value("memoryScope", std::string());
  const std::string scope2 = second.result.value("memoryScope", std::string());
  ASSERT_FALSE(scope1.empty());
  ASSERT_FALSE(scope2.empty());
  EXPECT_EQ(scope1.rfind("chat:selfcall:outer-shared:", 0), 0u) << scope1;
  EXPECT_EQ(scope2.rfind("chat:selfcall:outer-shared:", 0), 0u) << scope2;
  EXPECT_NE(scope1, scope2);
  EXPECT_NE(scope1, "chat:outer-shared");
  EXPECT_NE(scope2, "chat:outer-shared");
  EXPECT_NE(first.meta.value("isolatedSessionId", std::string()),
            second.meta.value("isolatedSessionId", std::string()));
}

/* ---------------------------------------------------------------------------
 * v3 integration / credential-cache tests
 * ------------------------------------------------------------------------- */

TEST(PhoenixSelfCallGateway, CredentialCacheReusesTokenAndFailsClosed) {
  using phoenix::selfcall::gateway::SelfCallCredential;
  SelfCallCredential credential;
  credential.configure("unit-test-secret");

  std::string first;
  std::string second;
  ASSERT_TRUE(credential.mint(first));
  ASSERT_TRUE(credential.mint(second));
  EXPECT_FALSE(first.empty());
  EXPECT_EQ(first, second); /* reused while inside the refresh window */
  EXPECT_TRUE(credential.verify(first));

  std::string tampered = first;
  const char replacement = tampered.back() == 'A' ? 'B' : 'A';
  tampered.back() = replacement;
  EXPECT_FALSE(credential.verify(tampered));

  /* A secret change invalidates the cached credential (fail closed). */
  credential.configure("different-secret");
  EXPECT_FALSE(credential.verify(first));

  /* Caller-supplied credentials are stripped before minting. */
  addon::AddonResult result;
  json payload{{"__selfCallToken", "caller-token"},
               {"authToken", "caller-auth"},
               {"sessionId", "s1"}};
  ASSERT_TRUE(credential.prepareAddonTool("phoenix", payload, result));
  EXPECT_FALSE(payload.contains("authToken"));
  EXPECT_NE(payload.value("__selfCallToken", std::string()), "caller-token");
  EXPECT_TRUE(credential.verify(payload["__selfCallToken"].get<std::string>()));

  /* Non-self-call addon types are untouched. */
  json mathPayload{{"x", 1}};
  addon::AddonResult mathResult;
  EXPECT_TRUE(credential.prepareAddonTool("math", mathPayload, mathResult));
  EXPECT_EQ(mathPayload, (json{{"x", 1}}));

  /* Empty secret: no mint, hook denies with token-mint-failed. */
  credential.clear();
  std::string unused;
  EXPECT_FALSE(credential.mint(unused));
  addon::AddonResult denied;
  json deniedPayload{{"__selfCallToken", "caller-token"}};
  EXPECT_FALSE(credential.prepareAddonTool("self", deniedPayload, denied));
  EXPECT_EQ(denied.meta.value("error", std::string()), "token-mint-failed");
  EXPECT_FALSE(deniedPayload.contains("__selfCallToken"));
}

TEST(PhoenixSelfCallGateway, BindingInstallsAndClearsRegistration) {
  autonomy::CognitionAutonomyManager cognition;
  phoenix::selfcall::gateway::GatewaySelfCallBinding binding;
  binding.install("binding-secret", cognition);
  EXPECT_TRUE(phoenix::selfcall::phoenixSelfCallHandlerInstalled());
  EXPECT_TRUE(phoenix::selfcall::phoenixSelfCallAuthorizerInstalled());

  auto module = module_mount::createPhoenixSelfCall();
  ASSERT_NE(module, nullptr);
  SelfCallRequest bad;
  bad.text = "hello";
  bad.authToken = "not-a-gateway-token";
  EXPECT_FALSE(module->authorized(bad));

  binding.clear();
  EXPECT_FALSE(phoenix::selfcall::phoenixSelfCallHandlerInstalled());
  EXPECT_FALSE(phoenix::selfcall::phoenixSelfCallAuthorizerInstalled());
}
