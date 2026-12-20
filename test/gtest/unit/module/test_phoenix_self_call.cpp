#include <gtest/gtest.h>

#include <memory>
#include <string>

#include "addon.hpp"
#include "addons/phoenix_self_addon.hpp"
#include "autonomy_stack.hpp"
#include "module_mount.hpp"
#include "phoenix_self_call.hpp"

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
