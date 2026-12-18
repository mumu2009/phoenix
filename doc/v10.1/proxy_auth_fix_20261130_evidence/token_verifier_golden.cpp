/* token_verifier_golden.cpp - isolated golden tests for phoenix::auth internal
 * token verifier / loopback prefix gate (v10.1 SECURITY FINDING B).
 *
 * TEST-ONLY.  Compiled standalone against the real auth_internal_token.hpp and
 * OpenSSL (no Phoenix runtime, no production ports, no config files):
 *
 *   g++ -std=c++20 -I<repo> -I<conan jwt-cpp/nlohmann/openssl includes> \
 *       token_verifier_golden.cpp -L<openssl lib> -lssl -lcrypto -o token_verifier_golden.exe
 *
 * Exit code 0 = every case passed.  Prints one PASS/FAIL line per case.
 */
#include "auth_internal_token.hpp"

#include <jwt-cpp/jwt.h>
#include <jwt-cpp/traits/nlohmann-json/defaults.h>

#include <chrono>
#include <cstdio>
#include <string>

namespace
{
    int g_pass = 0;
    int g_fail = 0;

    void check(bool cond, const std::string &name, const std::string &detail = std::string())
    {
        if (cond)
        {
            ++g_pass;
            std::printf("PASS  %s\n", name.c_str());
        }
        else
        {
            ++g_fail;
            std::printf("FAIL  %s%s%s\n", name.c_str(),
                        detail.empty() ? "" : "  (", detail.empty() ? "" : (detail + ")").c_str());
        }
    }

    long long nowSeconds()
    {
        return std::chrono::duration_cast<std::chrono::seconds>(
                   std::chrono::system_clock::now().time_since_epoch())
            .count();
    }

    std::string forgeNoExpToken(const std::string &secret)
    {
        return jwt::create()
            .set_type("JWT")
            .set_issuer("phoenix-internal")
            .set_subject("no-exp")
            .set_audience(std::string("internal"))
            .set_payload_claim("scope", jwt::claim(std::string("ops")))
            .sign(jwt::algorithm::hs256{secret});
    }

    /* Cross-implementation golden vector: header/payload/HMAC independently
       produced with Python's base64.urlsafe_b64encode + hmac/hashlib.  A change
       to claim set, JSON serialisation or signature encoding breaks this. */
    const char *kGoldenSecret =
        "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
    const long long kGoldenNow = 1767225600LL; /* 2026-01-01T00:00:00Z */
    const long long kGoldenTtl = 120LL;
    const char *kGoldenToken =
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
        "eyJhdWQiOiJpbnRlcm5hbCIsImV4cCI6MTc2NzIyNTcyMCwiaWF0IjoxNzY3MjI1NjAwLCJpc3MiOiJwaG9lbml4LWludGVybmFsIiwic2NvcGUiOiJvcHMiLCJzdWIiOiJnb2xkZW4tb3BzIn0."
        "dV9FM3pa1p8vFKN2WEBRCwNrQ-3v40AgwdtNkxFbg9o";

    /* alg=none / unsigned token for the same audience+subject. */
    const char *kNoneToken =
        "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."
        "eyJhdWQiOiJpbnRlcm5hbCIsImV4cCI6OTk5OTk5OTk5OSwic3ViIjoieCJ9.";
} // namespace

int main()
{
    using namespace phoenix::auth;

    /* --- 1. golden creation vector -------------------------------------- */
    std::string created;
    std::string createError;
    bool makeOk = createInternalToken(kGoldenSecret, kGoldenTtl, "golden-ops",
                                      created, &createError, kGoldenNow);
    check(makeOk, "createInternalToken succeeds", createError);
    check(created == kGoldenToken, "golden token bytes match Python cross-check");
    std::printf("      golden=%s\n", created.c_str());

    /* --- 2. valid verification (wall-clock token) ----------------------- */
    std::string liveToken;
    std::string liveCreateError;
    bool liveOk = createInternalToken(kGoldenSecret, 300, "golden-ops", liveToken,
                                      &liveCreateError, nowSeconds());
    check(liveOk, "createInternalToken succeeds (live clock)", liveCreateError);
    std::string subject;
    std::string verifyError;
    bool valid = verifyInternalToken(liveToken, kGoldenSecret, kInternalAudience,
                                     &subject, &verifyError);
    check(valid, "live token verifies", verifyError);
    check(subject == "golden-ops", "subject extracted", subject);

    /* --- 3. wrong secret ------------------------------------------------ */
    {
        std::string s, e;
        bool ok = verifyInternalToken(liveToken, std::string(64, 'a'), kInternalAudience, &s, &e);
        check(!ok, "wrong secret rejected", e);
    }

    /* --- 4. wrong audience ---------------------------------------------- */
    {
        std::string s, e;
        bool ok = verifyInternalToken(liveToken, kGoldenSecret, "gateway", &s, &e);
        check(!ok, "wrong audience rejected", e);
    }

    /* --- 5. tampered signature ------------------------------------------ */
    {
        std::string bad = liveToken;
        bad.back() = (bad.back() == 'A' ? 'B' : 'A');
        std::string s, e;
        bool ok = verifyInternalToken(bad, kGoldenSecret, kInternalAudience, &s, &e);
        check(!ok, "tampered signature rejected", e);
    }

    /* --- 6. expired token ----------------------------------------------- */
    {
        const long long t0 = nowSeconds() - 3600;
        std::string expired;
        std::string ce;
        bool mk = createInternalToken(kGoldenSecret, 60, "expired", expired, &ce, t0);
        std::string s, e;
        bool ok = mk && verifyInternalToken(expired, kGoldenSecret, kInternalAudience, &s, &e);
        check(mk && !ok, "expired token rejected", e);
    }

    /* --- 7. token without exp ------------------------------------------- */
    {
        const std::string noExp = forgeNoExpToken(kGoldenSecret);
        std::string s, e;
        bool ok = verifyInternalToken(noExp, kGoldenSecret, kInternalAudience, &s, &e);
        check(!ok && e == "missing-exp", "token without exp rejected", e);
    }

    /* --- 8. alg=none / unsigned ----------------------------------------- */
    {
        std::string s, e;
        bool ok = verifyInternalToken(kNoneToken, kGoldenSecret, kInternalAudience, &s, &e);
        check(!ok, "alg=none token rejected", e);
    }

    /* --- 9. empty secret ------------------------------------------------- */
    {
        std::string t, ce;
        bool mk = createInternalToken("", 120, "x", t, &ce, kGoldenNow);
        std::string s, e;
        bool ok = verifyInternalToken(liveToken, "", kInternalAudience, &s, &e);
        check(!mk && !ok, "empty secret refused (create and verify)", ce + "/" + e);
    }

    /* --- 10. expired golden vector is checked against the wall clock ----- */
    {
        /* kGoldenNow is 2026-01-01; whatever the host clock, this vector must
           either be valid (before exp) or rejected as expired, never accepted
           without an exp check.  Assert we are after/ before explicitly. */
        std::string s, e;
        bool ok = verifyInternalToken(kGoldenToken, kGoldenSecret, kInternalAudience, &s, &e);
        if (nowSeconds() < kGoldenNow + kGoldenTtl)
            check(ok, "golden vector valid before exp");
        else
            check(!ok, "golden vector expired after exp", e);
    }

    /* --- 11. loopback address predicate --------------------------------- */
    struct IpCase
    {
        const char *ip;
        bool loopback;
    };
    const IpCase ipCases[] = {
        {"127.0.0.1", true},
        {"127.0.0.1 ", true},
        {" 127.255.255.254", true},
        {"[::1]", true},
        {"::1", true},
        {"0:0:0:0:0:0:0:1", true},
        {"::ffff:127.0.0.1", true},
        {"::ffff:10.0.0.1", false},
        {"10.0.0.1", false},
        {"192.168.1.5", false},
        {"128.0.0.1", false},
        {"127.0.0", false},
        {"127.0.0.1.5", false},
        {"localhost", false},
        {"", false},
        {"not-an-ip", false},
        {"::2", false},
    };
    for (const auto &c : ipCases)
    {
        const bool got = isLoopbackIp(c.ip);
        check(got == c.loopback,
              std::string("isLoopbackIp(\"") + c.ip + "\")",
              got ? "got true" : "got false");
    }

    /* --- 12. legacy prefix gate truth table ----------------------------- */
    check(localPrefixTokenAllowed(true, true, "local-attacker-123"),
          "local-* allowed only with flag+loopback (allowed case)");
    check(!localPrefixTokenAllowed(false, true, "local-attacker-123"),
          "local-* rejected when flag off");
    check(!localPrefixTokenAllowed(true, false, "local-attacker-123"),
          "local-* rejected for non-loopback peer");
    check(!localPrefixTokenAllowed(true, true, "Bearer local-attacker-123"),
          "local-* prefix check is exact (no Bearer prefix)");
    check(!localPrefixTokenAllowed(true, true, kGoldenToken),
          "JWT is not treated as local-* token");

    std::printf("\n%d passed, %d failed\n", g_pass, g_fail);
    return g_fail == 0 ? 0 : 1;
}
