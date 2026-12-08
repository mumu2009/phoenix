# Proxy authentication / local-token prefix trust — Finding B fix

**Date:** 2026-11-30 · **Version:** v10.1 · **Finding:** `SECURITY FINDING B` from
[`auth_security_20261130.md`](auth_security_20261130.md) §4 (critical)

**Status: source implemented and verified in isolated instances; staged for the next maintenance
build.** The production processes were **not** restarted and were not contacted with any forged
token: gateway `phoenix_main.exe` pid **23536** (`127.0.0.1:5096`) and frontend pid **12788**
(`0.0.0.0:5081`) were left running. No `compile.bat` was executed, no git commit was made.

---

## 0. TL;DR

| Item | Result |
|---|---|
| Finding | The public frontend on `:5081` proxied every `^/api/.*` request **without authentication** and injected `Authorization: Bearer local-dev` when the client sent none; the gateway accepted **any** `Bearer local-*` token on prefix trust alone. Unauthenticated `GET :5081/api/mission/status` returned **200**. |
| Fix A (frontend) | `^/api/.*` now requires a real session: the stateless JWT the gateway verifies (and the user must exist in `auth/users.json`), an in-memory `local-…` session this process issued, or a signed internal ops token. Failures return **401 JSON**; `local-dev` injection is deleted. `/api/health` and `/auth/*` stay open. |
| Fix B (gateway) | `Bearer local-*` is honoured **only** when `auth.acceptLocalToken=true` **and** the TCP peer is loopback; otherwise **401** `invalid-token`. The default is **not** flipped (still `true`). A signed internal token (`HS256`, `aud=internal`, short `exp`, `scope=ops`, signed with `auth.jwtSecret`) is accepted instead, for ops scripts. |
| Migration | `build/tmp/supervisor.ps1` and `build/tmp/gateway_loop.ps1` no longer send `local-verify`; liveness probes moved to the unauthenticated `/api/health` allowlist, and protected ops calls mint a signed internal token via the new `build/tmp/phoenix_ops_auth.ps1`. |
| Evidence | Isolated instances (real product binary, own ports/stores): **36/36 PASS**. Golden verifier tests: **35/35 PASS**. The fake-401 hazard is reproduced: the *legacy* probe would reach 3/3 STALL; the migrated health/ops probes stay at 0 and never request a recycle. |
| Deploy | Build → restart the whole chain (JWT rotation + proxy auth take effect, prefix trust still on) → verify → **separate** gateway-only restart with `acceptLocalToken=false`. |
| One-line answer | **No** — the JWT-rotation restart must first replace the *long-lived* supervisor/wrapper processes (editing their scripts does not change the code already running in memory); if `acceptLocalToken` is flipped while the old supervisor is still probing `/api/mission/status` with `Bearer local-verify`, every probe 401s and 3/3 STALLs trigger a self-inflicted recycle loop. Restart + observe green first, then flip in a separate gateway-only restart. |

---

## 1. Root cause (confirmed in this code base)

1. **Proxy injection** — `frontend_server.cpp` `proxyApiCall` (old lines 5493–5499):
   ```cpp
   std::string auth = req->getHeader("authorization");
   if (auth.empty())
       auth = "Bearer local-dev";
   outgoing->addHeader("Authorization", auth);
   ```
2. **No proxy authentication** — the catch-all route `registerHandlerViaRegex("^/api/.*$", …)`
   forwarded everything; `/api/mission/status` is a gateway route, so the request never touched any
   frontend auth check.
3. **Gateway prefix trust** — `111_class_gatewayserver.inc` `authOK()` (old 5582):
   ```cpp
   if (acceptLocalToken_ && token.rfind("local-", 0) == 0) return true;
   ```
   No signature, no lookup, no expiry. The gateway is bound to loopback, but `:5081` is bound to
   `0.0.0.0` and proxies `/api/*`, so any host that can reach `:5081` got the full gateway API.

Result: `GET http://<host>:5081/api/mission/status` with no `Authorization` → **200** (verified on
the isolated instance in the previous audit and reproduced here as the legacy-window case).

---

## 2. Implementation

### 2.1 New shared verifier: `auth_internal_token.hpp` (header-only)

No build-list change is needed (header-only). Contract:

* **Create** — `phoenix::auth::createInternalToken(secret, ttlSec, subject, out, error, nowUnixSec)`
  produces an HS256 JWT with
  `iss=phoenix-internal`, `aud=internal`, `scope=ops`, `sub=ops-script` (configurable),
  `iat`, `exp = iat + ttl` (clamped to 1 s…24 h, default 120 s).
* **Verify** — `phoenix::auth::verifyInternalToken(token, secret, expectedAudience, &subject, &error)`
  fails closed unless: secret non-empty; HS256 signature valid; `exp` claim **present** (jwt-cpp
  only checks `exp` when present, so presence is enforced explicitly); `aud == internal`;
  `sub` non-empty. `alg=none`/other algorithms are rejected by `allow_algorithm(hs256)`.
* **Loopback gate (single source of truth)** —
  `localPrefixTokenAllowed(acceptLocalToken, peerIsLoopback, token)` returns true only for
  `acceptLocalToken && peerIsLoopback && token.rfind("local-", 0) == 0`.
* **`isLoopbackIp()`** accepts literal `127.0.0.0/8`, `::1`, `0:0:0:0:0:0:0:1`, `[::1]` and
  `::ffff:127.x.y.z`; it does **not** resolve `localhost` (no DNS dependency in a trust decision).

The audience is a compile-time constant `internal`, deliberately **not** configurable: an operator
edit could otherwise make the C++ verifier and the ops minting script disagree. The token TTL is
configurable (`auth.internalTokenTtlSec`, default 120) because only the minting side reads it.

### 2.2 Diff — modified tracked files

```diff
diff --git a/frontend_server.cpp b/frontend_server.cpp
@@ -31,6 +31,7 @@
 #include <jwt-cpp/jwt.h>
 #include <jwt-cpp/traits/nlohmann-json/defaults.h>
+#include "auth_internal_token.hpp"
@@ -5151,6 +5152,11 @@ void setupFrontendServer()
     const std::string jwtSecretRuntime = resolveConfig<std::string>("auth.jwtSecret", jwtSecret, "JWT_SECRET");
+    /* v10.1 Finding B: authenticate every proxied /api/* request instead of
+       injecting a prefix-trusted "local-dev" token.  Default on; the env/config
+       escape hatch exists only for an emergency rollback and is documented in
+       doc/v10.1/proxy_auth_fix_20261130.md. */
+    const bool proxyRequireAuth = resolveConfig<bool>("auth.proxyRequireAuth", true, "AUTH_PROXY_REQUIRE_AUTH");
@@ -5438,8 +5444,72 @@ void setupFrontendServer()
-    auto proxyApiCall = [aiApiBase, chatUpstreamTimeoutMs, apiUpstreamTimeoutMs, chatMaxInFlight, frontendHttpLog, &contextService](const drogon::HttpRequestPtr &req, std::function<void(const drogon::HttpResponsePtr &)> &&cb)
+    auto proxyApiCall = [aiApiBase, chatUpstreamTimeoutMs, apiUpstreamTimeoutMs, chatMaxInFlight, frontendHttpLog, &contextService, resolveAuthenticatedUser, proxyRequireAuth, jwtSecretRuntime](const drogon::HttpRequestPtr &req, std::function<void(const drogon::HttpResponsePtr &)> &&cb)
     {
+        /* v10.1 SECURITY FINDING B: the public frontend port is not a
+           credential-free gateway.  Every proxied /api/* request must carry a
+           valid session (the stateless JWT the gateway verifies, or an
+           in-memory local session issued by this process) or a signed internal
+           ops token.  Previously this lambda injected "Bearer local-dev" when
+           the caller sent no Authorization header and the gateway accepted any
+           "local-*" prefix -> unauthenticated API access on :5081. */
+        const std::string authPath = req->path();
+        if (authPath.rfind("/api/", 0) == 0 && proxyRequireAuth &&
+            req->method() != drogon::Options)
+        {
+            const std::string token = extractBearerToken(req);
+            bool authorized = false;
+            std::string authReason;
+            if (token.empty())
+            {
+                authReason = "missing-token";
+            }
+            else if (token.rfind("local-", 0) == 0)
+            {
+                /* A local-* token is only valid if THIS process issued it and
+                   still holds it in memory; a forged one is rejected here
+                   before it can reach the gateway's loopback prefix trust. */
+                UserRecord full;
+                authorized = resolveAuthenticatedUser(req, full);
+                if (!authorized)
+                    authReason = "invalid-local-session";
+            }
+            else
+            {
+                UserRecord full;
+                authorized = resolveAuthenticatedUser(req, full);
+                if (!authorized)
+                {
+                    /* Ops/soak callers use a short-lived HMAC token with
+                       aud=internal, signed with auth.jwtSecret (see
+                       auth_internal_token.hpp) instead of "local-verify". */
+                    std::string internalSubject;
+                    std::string internalError;
+                    authorized = phoenix::auth::verifyInternalToken(
+                        token, jwtSecretRuntime, phoenix::auth::kInternalAudience,
+                        &internalSubject, &internalError);
+                    if (!authorized)
+                        authReason = internalError.empty()
+                                         ? std::string("invalid-token")
+                                         : internalError;
+                }
+            }
+            if (!authorized)
+            {
+                auto resp = drogon::HttpResponse::newHttpResponse();
+                resp->setStatusCode(drogon::k401Unauthorized);
+                resp->setContentTypeString("application/json");
+                Json::Value out;
+                out["ok"] = false;
+                out["error"] = "unauthorized";
+                out["message"] = authReason;
+                resp->setBody(out.toStyledString());
+                std::cout << "[frontend-proxy] auth rejected path=" << authPath
+                          << " reason=" << authReason << std::endl;
+                cb(resp);
+                return;
+            }
+        }
         bool chatPath = false;
@@ -5490,13 +5560,11 @@ void setupFrontendServer()
-        // Forward caller credentials; for local/dev callers without an explicit
-        // Authorization header, inject the accepted local token so the gateway
-        // does not reject the proxied request with 401.
+        // Forward the caller's credentials verbatim.  For ^/api/.* they were
+        // validated above; /robots/* stays open.  Never inject a token here.
         std::string auth = req->getHeader("authorization");
-        if (auth.empty())
-            auth = "Bearer local-dev";
-        outgoing->addHeader("Authorization", auth);
+        if (!auth.empty())
+            outgoing->addHeader("Authorization", auth);
@@ -6019,7 +6087,7 @@ void setupFrontendServer()
-    drogon::app().registerHandler("/auth/config", [&userStore, allowRegister, enableEmailVerifyFlow, allowLocalAuthFallback, preferLocalAuthToken, devReturnToken](const drogon::HttpRequestPtr &, std::function<void(const drogon::HttpResponsePtr &)> &&cb)
+    drogon::app().registerHandler("/auth/config", [&userStore, allowRegister, enableEmailVerifyFlow, allowLocalAuthFallback, preferLocalAuthToken, devReturnToken, proxyRequireAuth](const drogon::HttpRequestPtr &, std::function<void(const drogon::HttpResponsePtr &)> &&cb)
@@ -6030,6 +6098,7 @@ void setupFrontendServer()
         out["devReturnToken"] = devReturnToken;
+        out["proxyRequireAuth"] = proxyRequireAuth;

diff --git a/main_hub_parts/000_section_before_config.inc b/main_hub_parts/000_section_before_config.inc
@@ -5,6 +5,7 @@
 #include <jwt-cpp/jwt.h>
 #include <jwt-cpp/traits/nlohmann-json/traits.h>
 #include <nlohmann/json.hpp>
+#include "auth_internal_token.hpp"

diff --git a/main_hub_parts/111_class_gatewayserver.inc b/main_hub_parts/111_class_gatewayserver.inc
@@ -5553,6 +5553,15 @@ private:
     auto path = req->path();
+    /* Unauthenticated allowlist (v10.1, documented in
+       doc/v10.1/proxy_auth_fix_20261130.md §3):
+         /api/health          liveness for supervisor.ps1 / gateway_loop.ps1
+         /api/system/status   public status/version
+         /context/reset, /context/knowledge   frontend context helpers
+       Everything else under /api/ requires a credential.  /auth/* never reaches
+       the gateway (it is served by the frontend). */
+    if (path == "/api/health")
+      return true;
@@ -5579,8 +5588,36 @@ private:
-    if (acceptLocalToken_ && token.rfind("local-", 0) == 0) {
-      return true;
+    /* Legacy local-* prefix trust: only when the operator flag is on AND the
+       TCP peer is loopback.  The flag stays true for this maintenance window;
+       it is flipped to false only after the ops scripts use internal tokens and
+       the health probe moved to /api/health. */
+    if (token.rfind("local-", 0) == 0) {
+      const bool loopback = req->peerAddr().isLoopbackIp();
+      if (phoenix::auth::localPrefixTokenAllowed(acceptLocalToken_, loopback,
+                                                 token)) {
+        return true;
+      }
+      lastAuthError_ = {"invalid-token",
+                        "local token rejected (acceptLocalToken disabled or "
+                        "non-loopback peer)",
+                        drogon::k401Unauthorized};
+      hasAuthError_ = true;
+      logSecurityEvent(std::string("auth failed path=") + path +
+                       " reason=local-token-rejected loopback=" +
+                       (loopback ? "1" : "0"));
+      return false;
+    }
+    /* Signed internal ops token (aud=internal, HS256, short exp) - the
+       replacement for prefix trust used by build/tmp ops scripts. */
+    {
+      std::string internalSubject;
+      std::string internalError;
+      if (phoenix::auth::verifyInternalToken(
+              token, jwtSecret_, phoenix::auth::kInternalAudience,
+              &internalSubject, &internalError)) {
+        return true;
+      }
+    }
     try {

diff --git a/main_hub_parts/116_section_tail.inc b/main_hub_parts/116_section_tail.inc
@@ -3025,7 +3025,9 @@ private:
                     recordReq->setPath("/context/record");
-                    recordReq->addHeader("Authorization", "Bearer local-dev");
+                    /* /context/record is a frontend-local route with no auth
+                       gate; do not send the retired "local-dev" prefix token
+                       (v10.1 Finding B). */
                     recordReq->setContentTypeCode(drogon::CT_APPLICATION_JSON);

diff --git a/config/research/w5_production_armed.json b/config/research/w5_production_armed.json
@@ -761,7 +761,10 @@
     "enabled": true,
-    "acceptLocalToken": true
+    "acceptLocalToken": true,
+    "proxyRequireAuth": true,
+    "internalTokenTtlSec": 120
   },
```

`config/phoenix.json` (gitignored, edited identically at the same `auth` block):

```diff
     "enabled": true,
-    "acceptLocalToken": true
+    "acceptLocalToken": true,
+    "proxyRequireAuth": true,
+    "internalTokenTtlSec": 120
```

The new keys:

| Key | Value | Read by |
|---|---|---|
| `auth.proxyRequireAuth` | `true` (default true in code) | frontend proxy; env `AUTH_PROXY_REQUIRE_AUTH`; emergency rollback only |
| `auth.internalTokenTtlSec` | `120` | ops minting script (`phoenix_ops_auth.ps1`); clamped 30–3600 |
| `auth.acceptLocalToken` | **`true` — deliberately unchanged** | gateway prefix trust (flag AND loopback) |

### 2.3 New files

| File | Purpose |
|---|---|
| `auth_internal_token.hpp` | Header-only create/verify/loopback-gate helpers (shared by frontend + gateway). |
| `build/tmp/phoenix_ops_auth.ps1` | PowerShell minting helper used by the ops/soak scripts. |
| `tests/gtest/unit/auth/test_internal_token.cpp` | Golden-unit tests (auto-picked by `compile_gtest.bat`'s `tests/gtest/**/*.cpp` glob). |
| `doc/v10.1/proxy_auth_fix_20261130_evidence/*` | Isolated build/run scripts + logs (this evidence). |

---

## 3. Unauthenticated allowlist (kept open on purpose)

| Surface | Route | Why |
|---|---|---|
| Frontend | `GET/POST /api/health` | liveness (`supervisor.ps1` / `gateway_loop.ps1`) |
| Frontend | `/auth/config`, `/auth/login`, `/auth/register`, `/auth/bootstrap`, `/auth/forgot`, `/auth/reset`, `/auth/verify*` | login and account flows must work before a token exists |
| Frontend | `/`, `/static/*`, `/manifest.json`, `/robots.txt`, favicon | login page assets |
| Gateway | `/api/health` | liveness allowlist, added explicitly to `authOK()`; the handler itself never called `authOK()` |
| Gateway | `/api/system/status`, `/context/reset`, `/context/knowledge` | pre-existing public routes (unchanged) |
| Gateway | any non-`/api/` path | pre-existing behaviour (frontend context helpers) |
| Gateway | `OPTIONS` | pre-flight, no state change |

`/auth/*` is served by the frontend, not the gateway. `/api/health` was already a dedicated frontend
handler and is unaffected by the regex proxy because Drogon prefers the exact route (verified live:
it still returns `"service":"phoenix-frontend"`).

**Residual (pre-existing, not part of Finding B):** the frontend's *dedicated* non-proxied `/api/*`
handlers (`/api/platform/*`, `/api/gguf/*`, `/api/status/panel`) do not call
`resolveAuthenticatedUser`. They are outside the catch-all proxy and were not changed here; they are
listed as a follow-up in §8.

---

## 4. Tests and isolated evidence

### 4.1 Golden tests for the token verifier

`doc/v10.1/proxy_auth_fix_20261130_evidence/token_verifier_golden.cpp` is compiled against the real
`auth_internal_token.hpp` (no Phoenix runtime) and cross-checks the produced bytes against an
independent Python `base64url + HMAC-SHA256` implementation.

```
$ g++ -std=c++20 -O1 -I<repo> -I<conan jwt-cpp/nlohmann/openssl> \
      token_verifier_golden.cpp -lssl -lcrypto -o token_verifier_golden.exe
$ ./token_verifier_golden.exe
...
35 passed, 0 failed
```

Coverage: golden byte vector, valid verification + subject, wrong secret, wrong audience, tampered
signature, expired token, missing `exp`, `alg=none`, empty secret (create+verify), the
golden-vector expiry boundary, 17 loopback address cases (incl. `::ffff:127.0.0.1`,
`::ffff:10.0.0.1`, `localhost`), and the `localPrefixTokenAllowed` truth table.

The same matrix (minus the wall-clock boundary case, which lives in the standalone binary) is in
`tests/gtest/unit/auth/test_internal_token.cpp`; it compiles cleanly against the gtest headers.

### 4.2 Isolated instances

The verification runs the **real product code** built with the changed sources, but as throw-away
instances with their own config/stores/ports. See
`doc/v10.1/proxy_auth_fix_20261130_evidence/`.

* Build: `build_isolated_exe.ps1` → `build/tmp/proxyfix_build/phoenix_proxyfix.exe`
  (72 translation units, parallel `-O0`; **no `compile.bat`**, no `taskkill`, production binaries
  untouched).
* Roots: `E:\079\v6.0Alixander\tmp\proxyfix_iso` and `…\proxyfix_iso_strict`, created by
  `prepare_proxyfix_iso.py`; each has its own `config/phoenix.json`, `auth/users.json`,
  `runtime_store`, and a marker `package.json` + `web/index.html` so `getProjectRoot()` resolves to
  the isolated root and the frontend actually registers its handlers.
* Every heavy/remote subsystem disabled (LLM URLs dead, transformer off, mission/autonomy/AGI/
  study/selfMind/summon/spark/robots/addons/edge off, redis isolated) — same isolation recipe as the
  previous auth audit.
* Ports: A gateway **5596** / frontend **5581** (`acceptLocalToken=true`, the staged default);
  B gateway **5696** / frontend **5681** (`acceptLocalToken=false`, the post-flip target).

### 4.3 Result matrix (`verify_proxy_auth.log`, 36/36 PASS)

| # | Instance | Request | Expected | Observed |
|---|---|---|---|---|
| a | A (`:5581`) | `GET /api/mission/status`, **no Authorization** | 401 | **401** `{"ok":false,"error":"unauthorized","message":"missing-token"}` |
| a | A (`:5596`) | `GET /api/mission/status`, no auth | 401 | **401** `unauthorized` |
| b | A (`:5581`) | register → `GET /auth/me` | 200 | **200** |
| b | A (`:5581`) | `GET /api/mission/status` with issued JWT | 200 | **200** |
| b | A (`:5596`) | `GET /api/mission/status` with issued JWT | 200 | **200** |
| c | A (`:5581`) | `GET /api/mission/status` + `Bearer local-attacker-123` | 401 | **401** `unauthorized` |
| c | A (`:5581`) | `GET /api/mission/status` + `Bearer local-verify` | 401 | **401** |
| c | A (`:5596`) | same forged `local-*` direct to gateway while flag=true | 200 (documented legacy window) | **200** |
| d | A (`:5581`) | `GET /api/mission/status` + signed internal token | 200 | **200** |
| d | A (`:5596`) | `GET /api/mission/status` + signed internal token | 200 | **200** |
| d | A (`:5581`) | expired internal token | 401 | **401** |
| d | A (`:5581`) | internal token, wrong audience | 401 | **401** |
| d | A (`:5596`) | internal token signed with wrong key | 401 | **401** `invalid-token` |
| — | B (`:5581`) | `GET /api/health`, no auth | 200 | **200** (allowlist) |
| — | B (`:5581`) | `GET /auth/config`, no auth | 200 | **200** |
| b | B (`:5581`) | register/login → `GET /api/mission/status` | 200 | **200** |
| — | B (`:5581`) | `POST /auth/login`, no auth | 200 + token | **200** + token |
| a | B (`:5581`) | `GET /api/mission/status`, no auth | 401 | **401** |
| c | B (`:5581`) | forged `local-*` through proxy | 401 | **401** |
| c | B (`:5596`) | forged `local-*` direct to gateway, flag=false | 401 | **401** `invalid-token` |
| — | B (`:5596`) | legacy `local-verify` direct (the **fake-401** case) | 401 | **401** `invalid-token` |
| — | B (`:5596`) | `GET /api/health`, no auth | 200 | **200** |
| d | B (`:5596`) | signed internal token, flag=false | 200 | **200** (**ops path survives the flip**) |
| d | B (`:5581`) | signed internal token through proxy | 200 | **200** |

### 4.4 Health gate / STALL-loop simulation (test e)

The supervisor counts a failed probe as `STALL`; 3 consecutive STALLs inside 600 s write
`recycle.request`, which makes the wrapper kill its own gateway child. The simulation mirrors that
counter against instance B (the fake-401 case) and never writes any file:

| Probe | Result |
|---|---|
| **Legacy** `GET /api/mission/status` + `Bearer local-verify` | **401 × 3 → `recycle=true` — the hazard is real** |
| **Migrated** `GET /api/health`, no auth | **200 × 5 → `stallCount=0`, no recycle** |
| **Migrated ops** `GET /api/mission/status` + signed internal token | **200 × 5 → `stallCount=0`, no recycle** |

Static assertions on the live script files also passed: neither script sends
`Authorization: Bearer local-verify` any more, both probe `/api/health`, and the supervisor's
protected calls go through `Get-PhoenixAuthHeaders`.

### 4.5 Production untouched

```
pids before/after: 23536 (gateway, 127.0.0.1:5096), 12788 (frontend, 0.0.0.0:5081)
GET 127.0.0.1:5081/api/health -> 200   GET 127.0.0.1:5096/api/health -> 200
no isolated listener left on 5596/5581/5696/5681
```

No forged token and no token of any kind was sent to production ports.

---

## 5. Ops-script migration

### 5.1 What changed

`build/tmp/phoenix_ops_auth.ps1` (new) reads `auth.jwtSecret` from
`config/phoenix.json` + `config/research/$AI_RESEARCH_PROFILE.json` (default
`w5_production_armed`, same merge order as `loadSharedRuntimeConfig()`), mints a fresh token per
call (`aud=internal`, `scope=ops`, `sub=ops-script`, `iss=phoenix-internal`, `exp=now+ttl`) and
returns `@{ Authorization = 'Bearer …' }`. If the secret is empty/unreadable it returns `@{}` — it
never forges with an empty key.

`build/tmp/supervisor.ps1`:

```diff
-$repo = (Get-Location).Path
+$repo = (Get-Location).Path
+# signed internal token for protected /api/* ops calls (v10.1 Finding B)
+$opsAuthHelper = Join-Path $PSScriptRoot 'phoenix_ops_auth.ps1'
+if (Test-Path -LiteralPath $opsAuthHelper) { . $opsAuthHelper }

 function ProbeGwTimed {
-        Invoke-RestMethod "$script:base/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec $ProbeTimeoutSec | Out-Null
+        Invoke-RestMethod "$script:base/api/health" -TimeoutSec $ProbeTimeoutSec | Out-Null

-        Invoke-RestMethod "$script:base/api/chat" … -Headers @{Authorization='Bearer local-verify'} `
+        Invoke-RestMethod "$script:base/api/chat" … -Headers (Get-PhoenixAuthHeaders $repo) `
     … same for /api/mission/assign, /api/mission/status, /api/mission/report, /api/cognition/autonomy/loop
```

The chat `Start-Job` computes the headers in the parent and passes them into the job (a job does not
inherit PowerShell functions).

`build/tmp/gateway_loop.ps1`:

```diff
-$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
+$repo = …
+# liveness = unauthenticated /api/health; protected ops calls need an internal token
+$opsAuthHelper = Join-Path $PSScriptRoot 'phoenix_ops_auth.ps1'
+if (Test-Path -LiteralPath $opsAuthHelper) { . $opsAuthHelper }

 function Healthy {
-    try { Invoke-RestMethod "http://127.0.0.1:$port/api/mission/status" -Headers @{Authorization='Bearer local-verify'} -TimeoutSec 10 | Out-Null; … }
+    try { Invoke-RestMethod "http://127.0.0.1:$port/api/health" -TimeoutSec 10 | Out-Null; … }
 }
```

Both scripts log the chosen credential path at startup. Syntax-checked with
`[System.Management.Automation.PSParser]::Tokenize` (all three scripts OK) and the minted signature
was independently verified with Python HMAC.

### 5.2 Timing constraint (important)

The internal token is signed with the **config** secret. The currently running gateway (pid 23536)
still holds the **old empty** secret in memory (auth is not hot-reloaded), so if the supervisor or
wrapper were restarted **now** (before the maintenance build/restart), their protected ops calls
would 401 — but their **health probes would stay green** (`/api/health`, no auth), so there is no
STALL loop. The scripts are parsed once at process start; editing them does not affect the running
instances. At the maintenance restart, new scripts + new binary + rotated secret start together, so
the internal token verifies.

### 5.3 Remaining sweep before the flag flip

`build/tmp/` still contains many **historical / one-off** scripts that send
`Bearer local-verify` (audit/probe/trace helpers from earlier windows). They are not launched by
`supervisor.ps1` or `gateway_loop.ps1`, but they will 401 after the flag flip. Before flipping:
`Select-String -Path build/tmp/*.ps1,build/tmp/**/*.ps1 -Pattern "Bearer local-verify"` and migrate
or delete them; production sources (`frontend_server.cpp`, `main_hub_parts/*`) contain no `local-dev`
injection after this change.

---

## 6. Activation order

The config-only JWT rotation from the previous round is already staged and both changes take effect
at the same **process restart** (auth is captured at startup, not hot-reloaded). Do **not** flip
`acceptLocalToken` in that restart.

### Phase 0 — before the window (no service impact)

1. Confirm the working tree contains the changes above; `git status` shows
   `frontend_server.cpp`, `main_hub_parts/{000,111,116}*.inc`, `config/research/w5_production_armed.json`
   modified and `auth_internal_token.hpp` untracked (never commit).
2. Confirm both live config files carry the same `auth.jwtSecret` (64 hex) and the new keys:
   ```powershell
   python -c "import json;print(json.load(open('config/phoenix.json'))['auth'])"
   ```
3. Sweep the remaining `local-verify` scripts (§5.3).

### Phase 1 — build

4. Run `compile.bat` **inside the maintenance window only** (it `taskkill`s `phoenix_main.exe` and
   `llama-server.exe`). Do not run it on a live box outside the window.
5. Sanity-check the new binary offline where possible (the isolated build in §4.2 is the pre-build
   proof; a post-build isolated smoke test can be repeated with the production binary copied to
   `tmp/`).

### Phase 2 — restart the whole chain (JWT rotation + proxy auth, prefix trust still on)

6. Restart `supervisor.ps1`, `gateway_loop.ps1`, gateway and frontend **together**. The supervisor
   and wrapper **must be new processes** — the scripts are parsed at start, so a still-running old
   supervisor keeps the old `/api/mission/status` + `local-verify` probe in memory no matter what is
   on disk. Record the old pids and verify the new ones differ (and that `supervisor.log` contains
   `ops auth: signed internal token enabled`). At this point:
   * the old empty-key JWTs are invalid → every user logs in again (already required by the rotation);
   * `:5081` now rejects unauthenticated `/api/*` and no longer injects `local-dev`;
   * `acceptLocalToken` is still `true`, so the old `local-verify` ops path still works as a
     fallback if any script was missed.

### Phase 3 — verify before flipping

7.
   ```powershell
   # proxy blocks anonymous API
   curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:5081/api/mission/status   # 401
   # login page + config still open
   curl.exe -s http://127.0.0.1:5081/auth/config
   # liveness (both)
   curl.exe -s http://127.0.0.1:5081/api/health
   curl.exe -s http://127.0.0.1:5096/api/health
   ```
8. Browser/API: login → `/auth/me` 200 → any `/api/*` 200; no-auth and forged `local-*` → 401.
9. Ops: check `runtime_store/long_run/supervisor.log` for
   `ops auth: signed internal token enabled` and `gateway healthy`; check `gateway_loop.log` for a
   healthy boot. Confirm the wrapper/supervisor did not write `recycle.request`.
10. Watch for 15–30 min: no `STALL`, no boot-watchdog recycle, ops mission traffic 200.

### Phase 4 — flip the flag (separate, gateway-only restart)

11. Set `auth.acceptLocalToken=false` in **both** config files
    (`config/phoenix.json` + `config/research/w5_production_armed.json`).
12. Restart the gateway (its wrapper recycles the child; or restart the chain) so the new value is
    loaded. The supervisor/wrapper need not change: their health probe is auth-free and their ops
    calls use the internal token.
13. Re-run the Phase 3 checks plus the strict-instance matrix (§4.3, instance B): no-auth 401,
    valid session 200, forged `local-*` 401, internal token 200, `/api/health` 200.

> The flag can be flipped only after step 9 is green. A gateway-only restart is enough for the flip,
> which is why bundling it with the JWT-rotation restart buys no safety and costs the observation
> point.

---

## 7. Rollback

| Level | Action | Effect / cost |
|---|---|---|
| Keep prefix trust (default state) | leave `auth.acceptLocalToken=true` in both config files | current state; no action |
| Undo the flip | set `auth.acceptLocalToken=true` in both files, restart the gateway | restores the legacy `local-*` window; ops scripts still work |
| Emergency: bypass proxy auth (not recommended) | set `auth.proxyRequireAuth=false` (env `AUTH_PROXY_REQUIRE_AUTH=false`) in both files, restart the frontend | re-opens anonymous `/api/*` on :5081; use only to recover a broken login/UI, then re-enable |
| Full code rollback | restore `frontend_server.cpp`, `main_hub_parts/{000,111,116}*.inc`, the overlay/base config from the previous build, remove `auth_internal_token.hpp`, rebuild, restart | restores the vulnerable proxy injection; treat :5081 as unauthenticated until re-fixed |

The JWT rotation rollback is unchanged from `auth_security_20261130.md` §7 (restore both
`config/backups/authfix_20261130/*.orig` and restart — restores the empty key, not recommended).
New config keys can simply be deleted; code defaults are `proxyRequireAuth=true` and
`internalTokenTtlSec=120`, so deleting them keeps the fix enabled.

---

## 8. Residual risk / follow-ups

1. **While `acceptLocalToken` is still `true`**, any process that can connect to the loopback
   gateway can still forge `local-*`. The production gateway is bound to `127.0.0.1`, and the public
   `:5081` proxy now rejects `local-*` before forwarding, so the remote path from Finding B is
   closed; the local-host path is closed by the flag flip (Phase 4).
2. **Frontend dedicated `/api/*` handlers** (`/api/platform/*`, `/api/gguf/*`, `/api/status/panel`)
   are not proxied and do not authenticate. Pre-existing; recommend adding
   `resolveAuthenticatedUser` checks in a follow-up (they can expose build/model/platform status,
   not the mission/chat API).
3. **Historical `local-verify` scripts** in `build/tmp/**` (§5.3) will 401 after the flip.
4. **JWT has no `exp`** and the gateway does not look up the user/role (previous audit §9); the proxy
   now at least requires the user to exist in `users.json`. Adding `exp`/`jti`/revocation is still
   recommended.
5. **Open registration** (`allowRegister=true`, effective email verification off) remains: anyone
   reaching `:5081` can create a `user` account and obtain a valid token. Not changed here.

---

## 9. One-line answer

**No — do not flip `acceptLocalToken` at the same restart as the JWT rotation.** The supervisor and
wrapper are long-lived PowerShell processes: editing `supervisor.ps1` / `gateway_loop.ps1` does not
change the code they are already executing. If the flag is flipped while an *old* supervisor is
still probing `/api/mission/status` with `Bearer local-verify`, that probe returns 401, three
consecutive 401s become `STALL`, and the wrapper recycles the gateway it just started. The rotation
restart must first restart those processes from the migrated scripts, move liveness to the
unauthenticated `/api/health`, and be observed green; then the flag flip is a separate gateway-only
restart (the migrated scripts are unaffected by it).

---

## 10. Files touched

| Path | Change |
|---|---|
| `auth_internal_token.hpp` | **new** — internal token create/verify + loopback prefix gate |
| `frontend_server.cpp` | proxy `/api/*` authentication, no `local-dev` injection, `proxyRequireAuth` config, `/auth/config` field |
| `main_hub_parts/000_section_before_config.inc` | include the new header |
| `main_hub_parts/111_class_gatewayserver.inc` | gateway: flag+loopback local gate, internal-token acceptance, `/api/health` allowlist |
| `main_hub_parts/116_section_tail.inc` | removed the last server-side `Bearer local-dev` header |
| `config/phoenix.json` | `auth.proxyRequireAuth=true`, `auth.internalTokenTtlSec=120` (gitignored file, edited) |
| `config/research/w5_production_armed.json` | same two keys (live overlay) |
| `build/tmp/phoenix_ops_auth.ps1` | **new** — internal-token minting for ops scripts |
| `build/tmp/supervisor.ps1` | `/api/health` probe; `Get-PhoenixAuthHeaders` for protected calls; startup log |
| `build/tmp/gateway_loop.ps1` | `/api/health` health check; helper dot-source |
| `tests/gtest/unit/auth/test_internal_token.cpp` | **new** — gtest golden verifier cases |
| `doc/v10.1/proxy_auth_fix_20261130_evidence/*` | build + isolated verification scripts and logs |
| `doc/v10.1/proxy_auth_fix_20261130.md` | this report |

Not touched: running processes (pid 23536 / 12788), `auth/users.json`, `compile.bat` execution,
git commits.
