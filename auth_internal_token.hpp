/* auth_internal_token.hpp - signed internal (ops) tokens + local-prefix gate.
 *
 * v10.1 SECURITY FINDING B (doc/v10.1/auth_security_20261130.md §4):
 *   - the public frontend proxy (^/api/.*) injected "Bearer local-dev" when the
 *     caller sent no Authorization header, and
 *   - the gateway accepted ANY "Bearer local-*" string on prefix trust alone.
 *     Unauthenticated GET :5081/api/mission/status -> 200.
 *
 * This header is the replacement mechanism for the only legitimate consumer of
 * the prefix trust (the ops/soak scripts): a short-lived HS256 JWT signed with
 * the same auth.jwtSecret the gateway already uses, carrying
 *   aud = "internal", scope = "ops", iss = "phoenix-internal", iat, exp
 * so it can be verified without any user store lookup, and so ops scripts can
 * keep probing protected /api/* routes after auth.acceptLocalToken is finally
 * set to false.
 *
 * Everything here is header-only on purpose: no build-list change is needed.
 *
 * Verification rules (fail closed):
 *   - non-empty secret;
 *   - HS256 signature valid for that secret (alg=none / other algs rejected by
 *     jwt-cpp's allow_algorithm);
 *   - exp claim present and not expired (jwt-cpp checks exp only if present, so
 *     presence is enforced here explicitly);
 *   - aud claim equals the expected audience ("internal");
 *   - sub claim non-empty.
 */
#pragma once

#include <jwt-cpp/jwt.h>
#include <jwt-cpp/traits/nlohmann-json/defaults.h>

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <string>

namespace phoenix
{
    namespace auth
    {
        inline constexpr const char *kInternalAudience = "internal";
        inline constexpr const char *kInternalIssuer = "phoenix-internal";
        inline constexpr const char *kInternalScope = "ops";
        inline constexpr long long kDefaultInternalTtlSec = 120;
        inline constexpr long long kMaxInternalTtlSec = 24LL * 60LL * 60LL;

        inline std::string trimCopy(const std::string &in)
        {
            size_t begin = 0;
            while (begin < in.size() && std::isspace(static_cast<unsigned char>(in[begin])))
                ++begin;
            size_t end = in.size();
            while (end > begin && std::isspace(static_cast<unsigned char>(in[end - 1])))
                --end;
            return in.substr(begin, end - begin);
        }

        inline std::string lowerCopy(std::string in)
        {
            std::transform(in.begin(), in.end(), in.begin(), [](unsigned char c)
                           { return static_cast<char>(std::tolower(c)); });
            return in;
        }

        /* True only for a literal loopback address.  We deliberately do NOT do
           a DNS lookup for "localhost" (an attacker-controlled resolver / hosts
           file must not widen the trust decision). */
        inline bool isLoopbackIp(const std::string &rawIp)
        {
            std::string ip = lowerCopy(trimCopy(rawIp));
            if (ip.size() >= 2 && ip.front() == '[' && ip.back() == ']')
                ip = ip.substr(1, ip.size() - 2);

            if (ip == "::1" || ip == "0:0:0:0:0:0:0:1")
                return true;

            /* IPv4-mapped IPv6: ::ffff:127.x.y.z */
            const std::string v4mapped = "::ffff:";
            if (ip.rfind(v4mapped, 0) == 0)
                ip = ip.substr(v4mapped.size());

            /* Plain IPv4: exactly four dotted decimal octets, 127.0.0.0/8. */
            int firstOctet = -1;
            size_t pos = 0;
            for (int part = 0; part < 4; ++part)
            {
                size_t dot = ip.find('.', pos);
                const bool last = (part == 3);
                if (last != (dot == std::string::npos))
                    return false; /* wrong number of octets */
                std::string piece = last ? ip.substr(pos) : ip.substr(pos, dot - pos);
                if (piece.empty() || piece.size() > 3)
                    return false;
                for (char c : piece)
                    if (!std::isdigit(static_cast<unsigned char>(c)))
                        return false;
                int value = std::atoi(piece.c_str());
                if (value < 0 || value > 255)
                    return false;
                if (part == 0)
                    firstOctet = value;
                if (!last)
                    pos = dot + 1;
            }
            return firstOctet == 127;
        }

        /* Single place for the legacy prefix-trust decision, so the gateway and
           its unit tests cannot drift: a "local-*" token is honoured ONLY when
           the operator flag is on AND the TCP peer is a loopback address. */
        inline bool localPrefixTokenAllowed(bool acceptLocalToken,
                                            bool peerIsLoopback,
                                            const std::string &token)
        {
            return acceptLocalToken && peerIsLoopback && token.rfind("local-", 0) == 0;
        }

        inline bool createInternalToken(const std::string &secret,
                                        long long ttlSeconds,
                                        const std::string &subject,
                                        std::string &outToken,
                                        std::string *error = nullptr,
                                        long long nowUnixSec = -1)
        {
            outToken.clear();
            if (secret.empty())
            {
                if (error)
                    *error = "empty-secret";
                return false;
            }
            long long ttl = ttlSeconds <= 0 ? kDefaultInternalTtlSec : ttlSeconds;
            ttl = std::max(1LL, std::min(ttl, kMaxInternalTtlSec));
            long long nowSec = nowUnixSec >= 0
                                   ? nowUnixSec
                                   : std::chrono::duration_cast<std::chrono::seconds>(
                                         std::chrono::system_clock::now().time_since_epoch())
                                         .count();
            const auto issuedAt = jwt::date{std::chrono::seconds{nowSec}};
            const auto expiresAt = jwt::date{std::chrono::seconds{nowSec + ttl}};
            try
            {
                outToken = jwt::create()
                               .set_type("JWT")
                               .set_issuer(std::string(kInternalIssuer))
                               .set_subject(subject.empty() ? std::string("ops-script") : subject)
                               .set_audience(std::string(kInternalAudience))
                               .set_issued_at(issuedAt)
                               .set_expires_at(expiresAt)
                               .set_payload_claim("scope", jwt::claim(std::string(kInternalScope)))
                               .sign(jwt::algorithm::hs256{secret});
                return true;
            }
            catch (const std::exception &e)
            {
                if (error)
                    *error = e.what();
                return false;
            }
            catch (...)
            {
                if (error)
                    *error = "token-create-failed";
                return false;
            }
        }

        inline bool verifyInternalToken(const std::string &token,
                                        const std::string &secret,
                                        const std::string &expectedAudience,
                                        std::string *subject = nullptr,
                                        std::string *error = nullptr)
        {
            if (subject)
                subject->clear();
            if (token.empty())
            {
                if (error)
                    *error = "empty-token";
                return false;
            }
            if (secret.empty())
            {
                if (error)
                    *error = "empty-secret";
                return false;
            }
            try
            {
                auto decoded = jwt::decode(token);
                jwt::verify()
                    .allow_algorithm(jwt::algorithm::hs256{secret})
                    .with_audience(std::string(expectedAudience))
                    .verify(decoded);
                /* jwt-cpp's exp check is opt-in on claim presence; internal
                   tokens must always be bounded in time. */
                if (!decoded.has_expires_at())
                {
                    if (error)
                        *error = "missing-exp";
                    return false;
                }
                if (!decoded.has_audience())
                {
                    if (error)
                        *error = "missing-audience";
                    return false;
                }
                const std::string sub = decoded.get_subject();
                if (sub.empty())
                {
                    if (error)
                        *error = "missing-subject";
                    return false;
                }
                if (subject)
                    *subject = sub;
                return true;
            }
            catch (const std::exception &e)
            {
                if (error)
                    *error = e.what();
                return false;
            }
            catch (...)
            {
                if (error)
                    *error = "invalid-token";
                return false;
            }
        }
    } // namespace auth
} // namespace phoenix
