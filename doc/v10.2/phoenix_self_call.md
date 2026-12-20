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
           -> addons/phoenix_self_addon.hpp :: PhoenixSelfAddon::handle
              -> module_mount::createPhoenixSelfCall()
                 -> ModuleRegistry::phoenixSelfCallFactory()
                    -> phoenix::selfcall::sharedPhoenixSelfCall()
                       -> PhoenixSelfCallModule::invoke
                          -> authorizer(request)  (gateway binding lambda:
                             SelfCallCredential::verify -> verifyInternalToken(
                               token, jwtSecret_, aud="internal"))
                          -> handler(request, options)  (gateway binding:
                             cognitionSelfCallHandler)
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
| `phoenix_self_call.hpp` | header-only `IPhoenixSelfCall`, request/result types, handler + authorizer registration, default module, fail-closed invoke, depth guard, isolated scope id |
| `addons/phoenix_self_addon.hpp` | header-only builtin addon of type `phoenix`; explicit-request only (`consider()` always 0, so it never self-offers); bridges addon payload to `module_mount::createPhoenixSelfCall()` |
| `phoenix_self_call_gateway.hpp` | additive gateway hook: `GatewaySelfCallBinding` (handler/authorizer RAII install + clear), `SelfCallCredential` (gateway-minted token + small cache), and the `observe()`/`iterate()` nested handler |
| `module_mount.hpp` | new `PhoenixSelfCallFactory` slot, `registerPhoenixSelfCallFactory`, `installDefaultPhoenixSelfCallFactory`, `createPhoenixSelfCall`, `factoryPresence()["phoenixSelfCall"]`; inline install-if-absent default registration for the self-call slot; install-if-absent defaults for every existing factory slot |
| `addons/builtin_registry.cpp` | registers `phoenix` in the builtin registry and default addon set |
| `main_hub_parts/111_class_gatewayserver.inc` | only additive hooks: include the gateway header, own one `GatewaySelfCallBinding`, install it in the constructor, and call `prepareAddonTool()` from `invokeAddonTool()` |
| `main_hub_parts/116_section_tail.inc` | `POST /api/phoenix/self-call` route; startup registration of default factories for all slots |
| `config/phoenix.json` | `addons.phoenixSelfCall.maxDepth` (default 1) |
| `test/gtest/unit/module/test_phoenix_self_call.cpp` | 16 gtests: factory presence/install-if-absent, auth fail-closed, isolated nested result, recursion bound, real cognition pipeline, addon routing, credential cache/verification, gateway binding install/clear |

## Factory registry improvements

`ModuleRegistry` keeps its 9 original slots plus the new self-call slot. At
startup `main.cpp` installs built-in concrete factories with `installDefault*Factory`
(set only if still empty) for redis sync, study engine, snapshot manager,
persona forest, spark array, gateway server and the self-call module; the three
learner slots are supplied by static registrations in `module_overrides/*`
(their TUs are linked by every build list).  Static registrations therefore win
over the built-in defaults, and the registry no longer silently falls back with
null slots.  The self-call default is registered by an inline variable in
`module_mount.hpp` (install-if-absent), so a future `module_overrides`
registration cannot lose to static-initialization order and no build-list entry
is needed.  Runtime presence is exposed by:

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

## v2 independent hardening (same call path, tighter fail-closed edges)

The module/addon path above is unchanged; the following edges were tightened
after an independent review and adversarial test pass:

* **Auth runs first**: `PhoenixSelfCallModule::invoke` calls `authorized()`
  before checking text or handler presence.  An unauthenticated caller always
  gets `unauthorized` (never `no-handler`/`empty-text`), so it cannot probe
  which parts of the path are installed, and a handler is never reached.
* **Credentials are gateway-minted only**: the `phoenix` addon reads only
  `__selfCallToken`; the old caller-controlled `authToken` fallback is removed,
  and both keys are erased from the handler's `options` bag.  (`authToken`
  remains on the request object because a trusted handler that re-invokes with
  a copy of the request must still pass the authorizer for recursion.)  The gateway's
  `invokeAddonTool` strips `__selfCallToken`/`authToken` from the caller payload,
  mints a fresh 60 s `aud=internal` token, and if minting fails (e.g. empty
  secret) denies the call with `token-mint-failed` instead of falling back.
* **Depth guard restores the previous depth** (RAII value restore, not a
  counter decrement), so handler exceptions at any nesting level leave the
  thread-local depth at 0 and later calls are unaffected.
* **HTTP route input validation**: `/api/phoenix/self-call` requires a JSON
  object with a string `text`, rejects empty text and text > 64 KiB.
* **Extra tests** (all in `test/gtest/unit/module/test_phoenix_self_call.cpp`):
  all ten factory slots' presence + install-if-absent round-trip; registration
  tokens generation-checked; unauthenticated calls never probe handler/text;
  authorizer exception fails closed; real internal-JWT cases (valid, empty,
  malformed, tampered, wrong secret, expired, `alg=none`); depth clamps
  (0 -> 1, 99 -> 4) and exception restore; handler non-object/nested failure;
  8-thread × 40 concurrent calls with unique isolated scope ids; addon rejects
  caller-supplied `authToken`, doesn't leak credentials to options, never
  self-offers, reports handler exceptions; repeated nested cognition calls use
  distinct `chat:selfcall:<caller>:<seq>` scopes.
* The existing 7 tests, `AddonOffers` (4), `ModuleResourceCrud` (11) and
  `SecurityPluginTest` (15) still pass: 48/48 in the lane's runner.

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

## v3: header-only integration, credential cache, and runtime

The third variant keeps the same fail-closed authorization boundary but removes
the integration flashpoints that made the self-call and blocker-repair lanes
collide:

* `phoenix_self_call.hpp` and `addons/phoenix_self_addon.hpp` are header-only;
  `phoenix_self_call.cpp` and `addons/phoenix_self_addon.cpp` were deleted.
  `compile.bat`, `compile_gtest.bat`, and `tools/build_rdk_x5.sh` therefore need
  no self-call source entries and are identical to merge base `da1b2e1`.
* The default factory is registered by an inline install-if-absent variable in
  `module_mount.hpp`.  `116_section_tail.inc` no longer installs the self-call
  default explicitly, so the default survives even if the startup registration
  block is reordered or replaced by another lane.
* All gateway self-call logic lives in the additive
  `phoenix_self_call_gateway.hpp`.  `111_class_gatewayserver.inc` only includes
  it, owns one `GatewaySelfCallBinding`, calls `install()` in the constructor,
  and calls `prepareAddonTool()` from `invokeAddonTool()`.  The explicit
  destructor and the old per-member registration token fields are gone; the
  binding clears generation-checked registrations on destruction.
* `SelfCallCredential` reuses one minted token for 30 s of its 60 s TTL.  Cache
  hits require the exact cached token and at least 2 s of remaining validity;
  every other token goes through the full `verifyInternalToken` path.  Cache
  state is cleared on `configure`/`clear`, an empty secret fails closed, and the
  caller's `__selfCallToken`/`authToken` fields are still stripped before mint.

Tests (v3 build, same toolchain as v2):

* `build/tester_v3/runner_v3.exe`: **50/50 passed**, 1.04 s wall / 0.56 s gtest.
  This includes the two new `PhoenixSelfCallGateway` tests and the previously
  slow `AddonNeverSelfOffersAndReportsHandlerErrors`, now 0 ms because the test
  uses the production offer threshold instead of forcing `collectOffers` to
  call `contribute()` on a score-0 search addon.
* `build/tester_v3/adv_runner_v3.exe` (independent adversarial suite, rebuilt
  against v3 headers): **9/9 passed**, 0.56 s wall.
* Live smoke: `build/v3/phoenix_v3.exe` on port 5193 / study-port 5194 with
  `--base-dir build/smoke_runtime_v3 --frontend-enabled=false` and a scratch pid
  file.  No-token/malformed/expired requests returned 401; a valid
  `aud=internal` token returned HTTP 200 with `meta.addon=phoenix`,
  `meta.module=phoenix-self-call`, `depth=1`, `nestedOk=true`, isolated scope
  `selfcall:live-smoke-session:1`, memory scope
  `chat:selfcall:live-smoke-session:1`, and live `agiPlan`, `emotionTensor`,
  `inferenceOptions`, and `studyLearn` fields.  A second call produced scope
  `selfcall:live-smoke-session:2`.  Missing text, non-string text, array body,
  and too-large text returned 400.  The candidate process was stopped; the
  production listener on 5081 was not touched.

Independent verification (module-v3 tester, separate scratch build): rebuilt the
11 test translation units from v3 source in 44.5 s, linked, and ran **50/50**
tests twice (0.65 s and 0.11 s wall); a separate 7/7 runtime suite covered token
rejection shapes, cache/config invalidation, credential stripping, stale-binding
generation checks, isolated scopes, and depth restoration.  Merge check against
blocker-repair `FETCH_HEAD` (`8b527bf`) with true merge base `da1b2e1`:
`git merge-tree` exits 0 with **zero conflicts** for the v3 file set (v2 had a
`compile_gtest.bat` conflict).  The only conflicts seen with the full working
tree are the pre-existing unrelated dirty `build/tmp/supervisor.ps1` and
`tools/supervisor_longrun.ps1`.
