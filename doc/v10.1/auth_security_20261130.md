# Auth security fix — empty JWT signing key (2026-11-30, v10.1)

Status: **config fix applied to the live config, verified in isolation, effective at the next
process restart.** No rebuild, no restart, no git commit. Gateway (pid 23536, 127.0.0.1:5096) and
frontend (pid 12788, 0.0.0.0:5081) were left running untouched.

---

## 0. TL;DR

| Item | Result |
|---|---|
| Finding | `auth.jwtSecret` was `""` while `auth.preferLocalToken=false` → the frontend signed HS256 JWTs with an **empty HMAC key**; the gateway verified with the same empty key. Any token can be minted without credentials. |
| Confirmed | By code reading **and** by an isolated reproduction (old config: forged empty-key JWT accepted with HTTP 200; fixed config: same token → 401 `invalid signature`). No token was forged against production. |
| Fix | 32-byte CSPRNG secret, 64 hex chars, written to **both** live config files (base + the `w5_production_armed` research overlay that actually wins at runtime). Backups kept. |
| `preferLocalToken` | Deliberately kept `false`. `true` is **not** the safer mode here — see §3.2. |
| Disruption | One re-login for every user at the next restart; no password reset, no data migration. Any restart already kills the memory-only local sessions, so rotation adds **zero incremental** disruption. |
| Live risk until restart | The running processes still hold the empty key in memory (auth is captured at startup, not hot-reloaded). **The vulnerability remains exploitable on the live ports until the next restart.** |
| Extra finding (unfixed, high) | The gateway accepts **any** `Bearer local-*` token, and the frontend proxy injects `Bearer local-dev` for unauthenticated `/api/*` calls. Verified in isolation: `GET /api/mission/status` with no credentials through :5081 → **200**. Rotation does not close this. See §4. |

---

## 1. Audit of the auth path

### 1.1 Live topology and which config is actually loaded

| Piece | Value observed |
|---|---|
| Gateway | `phoenix_main.exe`, pid **23536**, listens `127.0.0.1:5096` (port chosen by the wrapper, `build/tmp/gateway_loop.ps1`, from `CONTROLLER_PORT`; config `main.gateway.port` is 5080) |
| Frontend | `phoenix_main.exe --frontend-only=1`, pid **12788**, listens `0.0.0.0:5081`; child of the gateway (`spawnFrontendProcess`) |
| Launcher chain | `build/tmp/supervisor.ps1` (pid 5748) → `build/tmp/gateway_loop.ps1` (pid 14980) → gateway |
| **Effective config** | `config/phoenix.json` **+ overlay** `config/research/w5_production_armed.json` (the wrapper exports `AI_RESEARCH_PROFILE=w5_production_armed`; the frontend child inherits it and `loadSharedRuntimeConfig()` applies the same overlay) |
| Env overrides | `JWT_SECRET`, `AI_AUTH_JWT_SECRET`, `AUTH_JWT_SECRET`, `AI_AUTH_ACCEPT_LOCAL_TOKEN`, `AUTH_PREFER_LOCAL_TOKEN`, `AUTH_LOCAL_TOKEN_FALLBACK` are **not** set at machine/user/process level → the config files are authoritative |
| Live proof of the broken value | `runtime_store/long_run/gateway.err.log:3` (frontend stderr, inherited): `[auth] WARNING: auth.jwtSecret is empty -> stateless JWT tokens are FORGEABLE with this key. preferLocalToken=false (STATELESS JWT, UNSAFE until a strong secret is set).` |
| Live `/auth/config` | `preferLocalToken=false, localTokenFallback=true, allowRegister=true, requireEmailVerify=false` (unauthenticated, 200) |

### 1.2 Keys involved

| Key | Live value (before) | Read by | Effect |
|---|---|---|---|
| `auth.jwtSecret` | `""` | frontend `frontend_server.cpp:5153`; gateway `111_class_gatewayserver.inc:142` | HS256 key for signing **and** verification |
| `auth.preferLocalToken` | `false` | `frontend_server.cpp:5151` | `false` → issue stateless JWT (the forgeable mode); `true` → issue an in-process opaque `local-…` token |
| `auth.allowLocalTokenFallback` | `true` | `frontend_server.cpp:5145` | frontend also accepts `local-…` tokens in its own routes / falls back on JWT failure |
| `auth.acceptLocalToken` | `true` | gateway `111:140` | gateway accepts **any** `Bearer local-…` without verification (see §4) |
| `auth.userDb` | `./auth/users.json` | `frontend_server.cpp:5078` | resolved against the project root → `phoenix/auth/users.json`; **385 accounts**, one with role `admin` |
| `auth.allowRegister` / `requireEmailVerify` | `true` / effective `false` | `5141-5142` | public self-registration on :5081; email verification is off because `smtpEnabled=false` and `devReturnToken=false` |

### 1.3 Token lifecycle (code map)

- **Issue** — `frontend_server.cpp:5203-5221` (`issueToken`):
  - `allowLocalAuthFallback && preferLocalAuthToken` → `issueLocalAuthToken(username, 7 days)`:
    opaque `local-<user>-<ms>-<seq>`, stored **only in process memory**
    (`gLocalAuthSessions`, `frontend_server.cpp:328-360`).
  - otherwise → `jwt::create().set_type("JWT").set_subject(user).set_payload_claim("role",…)`
    `.sign(hs256{jwtSecretRuntime})`.
  - No `exp`, `iat`, `jti`, `iss` or `aud` claims. Decoded payload of a token issued by the
    verified instance: `{"role":"user","sub":"<user>"}` — a **non-expiring** bearer token.
- **Verify (frontend)** — `frontend_server.cpp:5223-5261` (`parseToken`): if the token starts with
  `local-` and the fallback is enabled, look it up in the in-memory map; otherwise
  `jwt::decode` + `jwt::verify().allow_algorithm(hs256{jwtSecretRuntime})`. On failure it retries
  the local-token path. `/auth/me` additionally requires the user to exist in `users.json`
  (`resolveAuthenticatedUser`, `5263-5269`).
- **Verify (gateway)** — `111_class_gatewayserver.inc:5549-5605` (`authOK`): skips auth for
  `/api/system/status`, `/context/reset`, `/context/knowledge` and non-`/api/` paths; accepts any
  `local-…` when `acceptLocalToken_`; otherwise `jwt::decode` + `jwt::verify().allow_algorithm(
  hs256{jwtSecret_})`. **Only the signature is checked — no user lookup, no role check, no expiry.**
- **Secret resolution** — `getOr()` returns the JSON value as-is when the key exists
  (`phoenix_config.hpp:171-182`), so the in-code fallback `"dev-secret-change-me"`
  (`frontend_server.cpp:979`) is **never** used while the key exists with `""`. The gateway child
  re-exports the resolved secret to the frontend as `JWT_SECRET` (`002_…inc:533-537`), so both
  processes share whichever value they loaded.
- **TTLs**: local token **7 days** (`5206`); email-verify token 24 h; password-reset token 60 min.
  The stateless JWT has **no TTL at all**.

### 1.4 Why the empty key is exploitable

HS256 is `HMAC-SHA256(key, header.payload)`. With `key=""` the signing key is public knowledge, and
`jwt-cpp` accepts an empty key (the isolated old-config instance both signed and verified with it).
The gateway never checks who the subject is, so a token with any `sub` (e.g. `admin`) and any `role`
grants access to every `/api/*` route. The frontend's `/auth/me` needs the username to exist, but the
gateway is the enforcement point for the whole API, so **no account is needed** to obtain full API
access.

---

## 2. Finding A — confirmed (requested finding)

**Title:** stateless JWTs signed with an empty HMAC key.

1. `config/phoenix.json:762` and `config/research/w5_production_armed.json:761` both carried
   `"jwtSecret": ""`; the overlay wins, so the live value was empty.
2. `preferLocalToken=false` selects the stateless-JWT path, i.e. the forgeable one.
3. Startup warning (already emitted by the code, `frontend_server.cpp:5154-5166`) proves the live
   state.
4. Reproduction in isolation (never against production, §5):
   - old config: forged empty-key JWT `{"sub":"admin","role":"admin"}` → `GET /api/mission/status`
     **200**;
   - fixed config: same token → **401** `{"error":"invalid-token","message":"invalid signature"}`.

**Severity:** critical (full authentication bypass / privilege escalation on the gateway API).

---

## 3. Fix applied (config only, no rebuild, no deploy)

### 3.1 The change

- Secret: 32 bytes from `RNGCryptoServiceProvider` (`RandomNumberGenerator`), lowercase hex,
  64 characters. Fingerprint `SHA-256(secret)[:16] = D921C854E55C4DDD` (the full value is in the
  two config files only; it is intentionally not reproduced in this report).
- Files edited (both must change, or the overlay re-introduces the empty key):
  1. `config/phoenix.json` → `auth.jwtSecret` (line 762)
  2. `config/research/w5_production_armed.json` → `auth.jwtSecret` (line 761)
- Nothing else was changed: `preferLocalToken`, `allowLocalTokenFallback`, `acceptLocalToken`,
  `userDb`, `enabled` keep their previous values.
- Effective (merged) auth block after the change, as computed by the same deep-merge the runtime
  uses:

```json
{"allowRegister":true,"requireEmailVerify":true,"devReturnToken":false,"smtpEnabled":false,
 "allowLocalTokenFallback":true,"preferLocalToken":false,"outboxDir":"./auth/outbox",
 "jwtSecret":"<64 hex chars, sha256[:16]=D921C854E55C4DDD>","userDb":"./auth/users.json",
 "enabled":true,"acceptLocalToken":true}
```

### 3.2 Why `preferLocalToken` stays `false` (evaluated, rejected)

The task suggested setting `preferLocalToken=true` "if that is the safer local-session mode". It is
safer **inside the frontend process only**, but it is not a usable mode for this deployment:

- A `local-…` token is valid only against the in-memory map of the process that issued it. The
  gateway is a **different process** with no such map, so its only way to accept those tokens is the
  prefix check `token.rfind("local-",0)==0` (`111:5582`) — i.e. **any** string starting with `local-`
  is accepted, by anyone.
- With `preferLocalToken=true`, every legitimate session would be a `local-…` token that the gateway
  cannot actually verify; with `preferLocalToken=false` plus a strong secret, the gateway verifies a
  real HMAC and the same secret is shared with the frontend (`002_…inc:533-537`).
- Conclusion: **JWT mode + a strong secret is the only mode where the gateway can authenticate
  anything.** `preferLocalToken=true` would not remove the `local-*` bypass and would break gateway
  verification.

### 3.3 Why the change is not active yet (important)

The auth values are cached at process start, not hot-reloaded:

- frontend: `jwtSecretRuntime` is captured **by value** into the `issueToken`/`parseToken` lambdas
  (`frontend_server.cpp:5153, 5203, 5223`);
- gateway: `jwtSecret_` is a constructor-initialised member (`111:142-144`);
- the config watcher's reload hook re-applies only `agi`, `subconscious`, `study` and
  `autonomyLoop` (`111:233-312`) — auth is absent;
- observed after the edit: `[config] hot reload applied (agi/subconscious/study/autonomyLoop)`
  twice, i.e. the two file writes triggered a reload that did **not** touch auth.

Therefore the running processes (pid 23536 / 12788) still sign **and** verify with the empty key.
**The config is staged; the vulnerability stays exploitable on :5096/:5081 until the next restart.**
No restart was performed (explicitly out of scope), and none was triggered indirectly.

### 3.4 Backups

`config/backups/authfix_20261130/`

| File | SHA-256 (before) | SHA-256 (after) |
|---|---|---|
| `phoenix.json.orig` / `config/phoenix.json` | `87AC0592A0E3B88FE517A6A22CDB6DE8CF8C8C38D514D2B33BC4BF05A06C3D5B` | `BB3C24782C22594267AFECE9104063E7A3653F3255F76D80B514EB4C274CB717` |
| `w5_production_armed.json.orig` / `config/research/w5_production_armed.json` | `E4679066975E3732C4537A6E0BA693D0101B795B13CF6B1E5E5DB6C3D4D76703` | `147E86A5DB7E37F6A20155E62EEA431288573FBCAE3DC4FB1F27A8BE61AF8425` |

No code change was required for this finding, so nothing was staged for a build.

---

## 4. Finding B — separate, high severity, NOT fixed here

**"local-" prefix trust + proxy-injected `local-dev` = unauthenticated API access through the public
frontend port.**

- Gateway `111:5582-5584`: `if (acceptLocalToken_ && token.rfind("local-", 0) == 0) return true;` —
  no signature, no lookup, no expiry.
- Frontend proxy `frontend_server.cpp:5496-5499`: when the client sends no `Authorization` header,
  the proxy **injects** `Authorization: Bearer local-dev`; client-supplied tokens are forwarded
  verbatim. The catch-all proxy route `^/api/.*$` (`7064-7066`) performs **no** authentication of
  its own.
- Consequence: the gateway is bound to 127.0.0.1, but :5081 is bound to 0.0.0.0 and proxies every
  `/api/*` call. Any host that can reach :5081 gets the full gateway API with **no credentials**.
- Verified on the isolated instance (never on production):
  - `GET :5081/api/mission/status` with no `Authorization` → **200** (proxy injected `local-dev`);
  - `GET :5296/api/mission/status` with `Bearer local-attacker-123` → **200**;
  - the same `local-…` string is rejected by the frontend (`/auth/me` → 401) because it is not in
    the in-memory map — i.e. the gateway's acceptance is unconditional prefix trust.

**Why it was not fixed by config in this round:** setting `auth.acceptLocalToken=false` would break
the production supervisor and wrapper health probes, which send
`Authorization: Bearer local-verify` to `/api/mission/status`
(`build/tmp/supervisor.ps1:123`, `build/tmp/gateway_loop.ps1:103,517,525,604,615,631,641`). The
supervisor records a failed probe as `STALL` and, after 3 consecutive STALLs inside 600 s,
writes `runtime_store/long_run/recycle.request`, which makes the wrapper kill and respawn its own
gateway child — a self-inflicted restart loop immediately after the maintenance restart.

**Recommended follow-up (needs build + test, one maintenance window):**
1. Frontend proxy: authenticate `/api/*` at :5081 with the existing `parseToken` +
   `resolveAuthenticatedUser` before forwarding; return 401 instead of injecting `local-dev`
   (removes the `5496-5499` fallback).
2. Gateway: replace the `local-` prefix check with a verifiable mechanism — e.g. the frontend
   forwards a short-lived internal HS256 JWT signed with a separate `auth.internalSecret`
   (audience `gateway`), or `local-` tokens are backed by a shared secret/token-hash store; delete
   `acceptLocalToken` prefix trust once nothing depends on it.
3. Migrate the ops scripts (`supervisor.ps1`, `gateway_loop.ps1`) to mint a real service JWT from
   the config secret (or a dedicated service account) instead of `local-verify`, then set
   `auth.acceptLocalToken=false` in **both** config files.
4. Regression: supervisor probe path, `/api/mission/status`, `/api/chat` with and without a token,
   frontend login → chat end-to-end.

---

## 5. Verification evidence (isolated instances only)

Three throw-away `phoenix_main` instances were run from `tmp/` (outside the project-root markers, so
they never load the production tree), on isolated ports, with isolated `runtime_store`/`auth`/
`sqlite`/redis endpoints and every heavy or remote subsystem disabled (LLM URLs pointed at dead
ports, `transformerMode=off`, mission/autonomyLoop/AGI/study/selfMind/summon/spark/robots/addons
off). Production processes were never contacted with a token.

### 5.1 Fixed config instance (auth block = candidate production block; ports 5196/5181)

```
config auth: jwtSecret length=64 sha256[:16]=D921C854E55C4DDD; preferLocalToken=False
             allowLocalTokenFallback=True acceptLocalToken=True userDb=./auth/users.json
1) GET fe/auth/config -> 200  {..., "preferLocalToken": false, ...}
2) POST fe/auth/register (isolated store) -> 200
   issued token prefix='eyJhbGciOiJI...' length=137 segments=3
3) GET fe/auth/me              [NEW-secret token] -> 200  {"ok":true,"user":{...}}
4) GET gw/api/mission/status   [NEW-secret token] -> 200
5) GET gw/api/mission/status   [no token]         -> 401  {"error":"unauthorized"}
6) GET fe/auth/me              [JWT signed with OLD empty secret] -> 401
7) GET gw/api/mission/status   [JWT signed with OLD empty secret] -> 401  {"error":"invalid-token","message":"invalid signature"}
8) GET gw/api/mission/status   [built-in default 'dev-secret-change-me' JWT] -> 401
9) GET gw/api/mission/status   [wrong 64-char secret JWT] -> 401
10) GET fe/auth/me             [forged 'local-attacker-123'] -> 401
11) GET gw/api/mission/status  ['local-attacker-123'] -> 200   <- finding B
12) GET fe/api/mission/status  [no Authorization] -> 200       <- finding B
```

Decoded claims of the issued token: header `{"alg":"HS256","typ":"JWT"}`, payload
`{"role":"user","sub":"…"}` (no `exp`/`iat`/`jti`).

### 5.2 Old (empty-secret) instance vs fixed instance (ports 5296/5281 and 5196/5181)

The old instance reproduces the reported live state (it prints the same `[auth] WARNING: auth.jwtSecret
is empty …`).

```
1) old instance register 'victim_…' -> 200; JWT signed with the empty key
2) OLD   fe/auth/me with that token -> 200
3) FIXED fe/auth/me with the same token -> 401
4) OLD   gw/api/mission/status with FORGED empty-secret JWT (sub=admin) -> 200   <- vulnerability reproduced
5) FIXED gw/api/mission/status with the same forged JWT -> 401 {"error":"invalid-token","message":"invalid signature"}
```

### 5.3 Instance built from the **actual live production files** (post-change, ports 5396/5381)

`prepare_live.py` merges `config/phoenix.json` + `config/research/w5_production_armed.json` exactly
like `loadSharedRuntimeConfig()` and copies the auth block verbatim; only ports/paths/subsystems are
overridden. Startup printed **no** `[auth] WARNING`.

```
config auth (from live files): {... "jwtSecret":"<64 hex>", "preferLocalToken":false ...}
1) register 'prodprobe_…' -> 200
2) token: segments=3 prefix=eyJhbGciOi...
3) fe/auth/me              [new token] -> 200
4) gw/api/mission/status   [new token] -> 200
5) fe/auth/me              [OLD empty-secret forged JWT] -> 401
6) gw/api/mission/status   [OLD empty-secret forged JWT] -> 401 "invalid signature"
7) gw/api/mission/status   [no token] -> 401
```

### 5.4 Production after the config edit (read-only checks)

```
PROD GET /              -> 200 len=2293        (login page HTML)
PROD GET /auth/config   -> 200 {"preferLocalToken":false,...}
effective merged auth.jwtSecret: length=64 sha256[:16]=D921C854E55C4DDD
matches the secret used by the isolated verification: True
```

Evidence artifacts (logs + the exact scripts that were run):
`doc/v10.1/auth_security_20261130_evidence/`.

---

## 6. Disruption analysis

**What breaks when the new secret takes effect (i.e. at the next process restart):**

| Session class | Effect | User action |
|---|---|---|
| Stateless JWTs issued before the restart (signed with the old empty key) | **Rejected** (`invalid signature`) | log in again |
| Local `local-…` tokens (if any existed) | Gone — they live only in process memory and die on **any** restart | log in again |
| Browser cookies/localStorage holding an old JWT | Invalid; the UI's next `/auth/me` returns 401 → login page | log in again |
| Passwords, salts, `users.json` records, roles | Unchanged — no migration, no reset | none |
| Supervisor / wrapper probes (`Bearer local-verify`) | Unaffected (`acceptLocalToken` unchanged) | none |
| Frontend ↔ gateway JWT handshake | Works: both read the same `auth.jwtSecret` (and the gateway exports it to the child as `JWT_SECRET`) | none |

- **Number of affected users:** 385 accounts in `auth/users.json` (including one `admin`).
- **Incremental disruption from the rotation: none.** Any restart of the gateway (or of the
  frontend) already invalidates every memory-only local session; the stateless JWTs are the only
  thing the secret change additionally invalidates. Since both processes must restart for the
  secret to take effect, "rotate at the next restart" costs exactly the re-login the restart
  already costs.
- **No dual-secret window is needed** for availability. A dual-secret verifier (accept old **and**
  new key for a grace period) would preserve the old JWTs, but it is a code change and the old key
  is *empty/public*, so those tokens must be considered forged anyway — they should not be carried
  over.

**Least-disruptive path (recommended):**
1. Leave the staged config in place; do **not** restart now.
2. Announce: at the next planned maintenance restart, all users must sign in once.
3. At that restart, verify `GET /auth/config`, one real login → `/auth/me` 200 → a `/api/*` call
   with the issued token, and check that `gateway.err.log` no longer contains the `[auth] WARNING`.
4. Treat every token issued before the restart as compromised (the old key was public).

**If a restart cannot be scheduled:** there is no way to activate a config-only secret rotation
without one restart. The residual risk is "anyone who can reach :5081/:5096 can forge an admin
token", i.e. the current state must be treated as **unauthenticated**. Mitigate in the meantime by
network-restricting :5081 to trusted hosts / loopback until the maintenance restart.

---

## 7. Rollback

Config-only, no data involved:

```powershell
Copy-Item 'config\backups\authfix_20261130\phoenix.json.orig'                'config\phoenix.json' -Force
Copy-Item 'config\backups\authfix_20261130\w5_production_armed.json.orig'   'config\research\w5_production_armed.json' -Force
```

- **Before the maintenance restart:** rollback is instant and invisible — the running processes
  never loaded the new value anyway.
- **After the maintenance restart:** rollback needs another restart (same re-login cost) and
  restores the vulnerable empty key — not recommended except to recover from an unrelated incident.
- Verify after rollback: the two SHA-256 values in §3.4 (`87AC…`, `E467…`) are restored.

---

## 8. Other empty / placeholder secrets in the config

Scanned the effective config (all `config/*.json`, all `config/research/*.json`) for keys whose name
matches `secret|token|pass|password|apikey|credential` and whose value is empty or a known
placeholder, plus the on-disk credential files.

| Key / file | Value | Where | Assessment |
|---|---|---|---|
| `auth.jwtSecret` | `""` → **fixed** (64 hex) | `config/phoenix.json`, `config/research/w5_production_armed.json` | **This finding.** Still empty in the inactive templates: `phoenix.example.json`, `phoenix.pre_coldstart.json`, `phoenix.prelive-10.10b/10.12/10.15.json`, and all 8 `config/research/*.json` profiles (`rows_ab_units`, `rows_relevance_units`, `m1_fullchain_units`, `w5_production_armed` — fixed, `tipfix_*`, `summary_tuned` …). They are not loaded, but a future profile switch would re-introduce the empty key. |
| `crud.http.token` | `""` | both live files | No dedicated CRUD token; CRUD routes are gated by the gateway `authOK` anyway (`116:7966`). Empty means "no second factor", not an open door by itself. |
| `smtp.pass` (and `smtp.host/user/from`) | `""` | both live files | Inert: `auth.smtpEnabled=false` and `smtpEnabled` is false, so mail is written to `auth/outbox/` instead of sent. |
| `model_deployment.llm.remoteToken`, `.vision.remoteToken`, `.speech.remoteToken` | `""` | both live files | Inert: every placement is `local`; would be a credential only for remote model backends. |
| `config/edge_devices.env` | `PHOENIX_EDGE_PASS=root` | file (gitignored) | **Weak default** SSH password for the edge devices. Not part of the auth path, but it is a real credential placeholder; replace with a generated password and rotate. |
| `config/edge_devices.json` | `"user":"root"`, `"pass_env":"PHOENIX_EDGE_PASS"` | file | Correct pattern (indirection, no inline password). |
| `phoenix/auth/users.json` | 385 accounts incl. `admin`, `test_pwdisrootroot`, `autotest_*`, `bench_*`, `uie2e_*`, `manual_*` | data file | Not a secret, but test residue with predictable names. Recommend pruning inactive test accounts and auditing the `admin` password. |
| `monitor.llamaPid`, `search.endpoint`, `summon.*.modelPath` empties | `""` | config | Not credentials; listed only to close the scan. |

---

## 9. Adjacent observations (not changed)

1. **JWT has no expiry** (`5203-5221`): even with a strong key, a stolen token is valid forever and
   cannot be revoked. Add `exp`/`iat`/`jti` (e.g. 24 h) and a small revocation set — code change.
2. **Gateway does not look up the user or role** (`authOK`): any validly signed token is accepted,
   whatever the `sub`. If the secret leaks, every name works. Consider checking `sub` against the
   user store or at least requiring a known claim.
3. **Unauthenticated gateway routes** by design: `/api/system/status`, `/context/reset`,
   `/context/knowledge` (`111:5556-5561`). `/context/reset` mutates context state with no auth —
   worth re-checking whether that is intended on a shared host.
4. **Open registration**: `allowRegister=true` and effective `requireEmailVerify=false`
   (`smtpEnabled=false`, `devReturnToken=false`) → anyone who can reach :5081 can create an account
   and obtain a valid token (role `user`). Consider closing registration or enabling verification.
5. **Password hashing** is a custom 64-bit iterated `std::hash` loop (`frontend_server.cpp:936-948`),
   not bcrypt/argon2; salts come from `mt19937(random_device)` (`918-930`). Not exploited here, but
   it is a weak KDF for a production login.
6. The `[auth] WARNING` is emitted by the **frontend** and lands in the gateway's stderr file
   (`gateway.err.log`) because the child inherits the redirection — useful, but easy to miss; a
   structured `/auth/config` field (e.g. `jwtSecretConfigured`) would make monitoring simpler.

---

## 10. Reproduction runbook (re-runnable)

Scripts are in `doc/v10.1/auth_security_20261130_evidence/`. They recreate the three isolated roots
under `tmp/` (deleted after the audit) and read the secret from the current
`config/phoenix.json`, so a re-run always exercises the configured key.

```powershell
$py = 'phoenix\Python314\python.exe'
$ev = 'phoenix\doc\v10.1\auth_security_20261130_evidence'
# 1) fixed-config instance (gateway 5196 / frontend 5181)
& $py "$ev\prepare_iso.py"
& $py "$ev\prepare_live.py"     # 2) instance built from the live files (5396 / 5381)
& $py "$ev\prepare_old.py"      # 3) old empty-secret instance (5296 / 5281)
# start each pair with CONTROLLER_PORT / FRONTEND_PORT / AI_API_BASE as in the scripts' comments,
# then:
& $ev\verify_auth.ps1 ; & $ev\verify_live.ps1 ; & $ev\verify_old.ps1
```

**Safety rules used and to be kept:** never send a forged token to :5096/:5081; the proof is
produced only on isolated instances; no `compile.bat`; no `git commit`; no restart of the live
processes.

---

## 11. Files touched

| Path | Change |
|---|---|
| `config/phoenix.json` | `auth.jwtSecret`: `""` → 64-hex random (line 762) |
| `config/research/w5_production_armed.json` | `auth.jwtSecret`: `""` → the same 64-hex value (line 761) |
| `config/backups/authfix_20261130/phoenix.json.orig` | new (backup) |
| `config/backups/authfix_20261130/w5_production_armed.json.orig` | new (backup) |
| `doc/v10.1/auth_security_20261130.md` | this report |
| `doc/v10.1/auth_security_20261130_evidence/*` | verification logs + scripts |

Not touched: running processes, `auth/users.json`, any `.cpp/.hpp/.inc`, `compile.bat`, git.
