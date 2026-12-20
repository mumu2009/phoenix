# Phoenix self-call module (v10.2)

Phoenix can now call **itself** as a module through the same module-mount / addon
path that mounts every other pluggable component. This is a genuine nested
in-process invocation, not a mission child box, not a second process, and not a
prompt-side trick.

## Exact call path

```
POST /api/phoenix/self-call            (gateway route, authOK required)
  -> GatewayServer::invokeAddonTool(call{type="phoenix", input=text})
     -> RuntimeState::runAddonTool(text, payload{__addonType="phoenix",
                                                 __selfCallToken=<HS256 JWT>})
        -> addon::AddonManager::run
           -> addons/phoenix_self_addon.cpp :: PhoenixSelfAddon::handle
              -> module_mount::createPhoenixSelfCall()
                 -> ModuleRegistry::phoenixSelfCallFactory()
                    -> phoenix::selfcall::sharedPhoenixSelfCall()
                       -> PhoenixSelfCallModule::invoke
                          -> authorizer(request)  (GatewayServer lambda:
                             verifyInternalToken(token, jwtSecret_, aud="internal"))
                          -> handler(request, options)  (GatewayServer::
                             handlePhoenixSelfCall)
                             -> CognitionAutonomyManager::observe(...)
                             -> CognitionAutonomyManager::iterate(...)
                                on scope "selfcall:<callerSession>:<seq>"
                          -> SelfCallResult{ok, handled, reply, result, meta}
              <- AddonResult{handled, reply, meta{addon:"phoenix", ok, result}}
        <- sealed units / reply
     -> HTTP JSON {ok, handled, reply, meta}
```

The model-facing tool path uses the same chain: an addon tool call with type
`phoenix` (for example `[[ADDON:phoenix ...]]` in a reply, or
`resolveToolIntent` naming the phoenix tool) enters at
`GatewayServer::invokeAddonTool` exactly like the HTTP route.

## Components

| File | Role |
| --- | --- |
| `phoenix_self_call.hpp/.cpp` | `IPhoenixSelfCall`, request/result types, handler + authorizer registration, default module, fail-closed invoke, depth guard, isolated scope id, factory registration |
| `addons/phoenix_self_addon.hpp/.cpp` | builtin addon of type `phoenix`; explicit-request only (`consider()` always 0, so it never self-offers); bridges addon payload to `module_mount::createPhoenixSelfCall()` |
| `module_mount.hpp` | new `PhoenixSelfCallFactory` slot, `registerPhoenixSelfCallFactory`, `installDefaultPhoenixSelfCallFactory`, `createPhoenixSelfCall`, `factoryPresence()["phoenixSelfCall"]`; install-if-absent defaults for every existing factory slot |
| `addons/builtin_registry.cpp` | registers `phoenix` in the builtin registry and default addon set |
| `main_hub_parts/111_class_gatewayserver.inc` | installs handler/authorizer, mints short-lived internal token, allow-lists `phoenix` in `invokeAddonTool`, implements `handlePhoenixSelfCall` |
| `main_hub_parts/116_section_tail.inc` | `POST /api/phoenix/self-call` route; startup registration of default factories for all slots |
| `config/phoenix.json` | `addons.phoenixSelfCall.maxDepth` (default 1) |
| `test/gtest/unit/module/test_phoenix_self_call.cpp` | 7 gtests: factory presence, install-if-absent, auth fail-closed, isolated nested result, recursion bound, real cognition pipeline result, addon routing |

## Factory registry improvements

`ModuleRegistry` keeps its 9 original slots plus the new self-call slot. At
startup `main.cpp` installs the built-in concrete factory for each slot with
`installDefault*Factory` (set only if still empty), so `module_overrides`
static registrations still win while the registry no longer silently falls back
with null slots. Runtime presence is exposed by:

* `module_mount::ModuleRegistry::instance().factoryPresence()` (adds
  `phoenixSelfCall`), and
* the existing module resource `module_mount/factories`
  (`GET /api/modules/module_mount/resources/factories`).

Startup also logs `[module_mount] factoryPresence={...}` once.

## Auth and isolation

* **Auth**: the gateway mints an HS256 internal token (`aud=internal`,
  `iss=phoenix-internal`, 60 s TTL) for every `phoenix` addon call. The
  self-call module fails closed when no authorizer is installed or the token is
  missing/invalid/expired. The HTTP entry itself is covered by the gateway's
  normal `authOK` gate.
* **Isolation**: every self-call receives a fresh
  `selfcall:<callerSession>:<sequence>` id. The nested handler binds that id as
  its `sessionId`/`contextTag`/memory scope (`chat:selfcall:...`), so the
  caller's chat/mission scope is not read or written by the nested cycle.
* **Recursion**: a thread-local nesting counter plus `maxDepth` (config
  `addons.phoenixSelfCall.maxDepth`, clamped 1..4) rejects deeper self-calls with
  `recursion-limit`. The phoenix addon never self-offers, preventing accidental
  loops through the offer/contribute broadcast.
* **No restart**: the self-call runs inside the existing gateway process; no
  production process restart or second process is required.

## Tests

The gtest file is part of the normal `compile_gtest.bat` source set. The
targeted runner used for this lane was linked against the lane's cached
objects and gtest 1.14.0; all 7 tests pass:

```
ModuleFactoryRegistry.SelfCallFactoryRegisteredAndPresenceExposed
ModuleFactoryRegistry.InstallDefaultDoesNotOverwriteExistingFactory
PhoenixSelfCallTest.UnauthorizedSelfCallDoesNoWork
PhoenixSelfCallTest.NestedInvocationReturnsRealResultOnIsolatedScope
PhoenixSelfCallTest.RecursionIsBoundedByMaxDepth
PhoenixSelfCallTest.NestedCognitionPipelineReturnsRealIterateResult
PhoenixSelfCallTest.AddonRoutesExplicitPhoenixRequestThroughModuleFactory
```

Regression run against the new code: the same runner also passed
`AddonOffers` (4/4), `ModuleResourceCrud` (11/11), and `SecurityPluginTest`
(15/15); 37/37 total.

## Live smoke (candidate binary, no production restart)

A candidate `phoenix_selfcall.exe` was built from the lane and started on an
alternate port with a scratch base dir. Startup logged all ten factory slots
present, including:

```
[module_mount] factoryPresence={"adversarialLearner":true,"gatewayServer":true,
"gnnGaLearner":true,"personaForestAverager":true,"phoenixSelfCall":true,
"redisSynchronizer":true,"reinforcementLearner":true,"snapshotManager":true,
"sparkArray":true,"studyEngine":true}
```

`POST /api/phoenix/self-call` with a signed internal token (the gateway's
configured JWT secret, `aud=internal`) returned HTTP 200 with:

* `meta.addon = "phoenix"`, `meta.module = "phoenix-self-call"`,
  `meta.depth = 1`, `meta.nested = true`, `meta.nestedOk = true`
* `meta.isolatedSessionId = "selfcall:live-smoke-session:1"`
* real `meta.result.memoryScope = "chat:selfcall:live-smoke-session:1"` and a
  matching `sessions[0].sessionId`, plus live `agiPlan`, `emotionTensor`,
  `inferenceOptions`, `studyLearn` fields from the nested cycle
* the same request without a token returned HTTP 401; the candidate process was
  stopped afterwards, production processes were not touched.
